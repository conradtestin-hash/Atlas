import { useEffect, useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  Activity, BarChart3, Bookmark, Check, ChevronDown, CircleAlert, LayoutDashboard,
  Database, FlaskConical, RefreshCw, Save, ShieldCheck, SlidersHorizontal, Settings, TrendingUp, Wallet
} from 'lucide-react';

type Strategy = {
  name: string; horizon_days: number; capital: number; max_loss_pct: number;
  target_return_pct: number; primary_count: number; alternate_count: number;
  speculative_cap: number; min_price: number; min_avg_volume: number;
  max_atr_pct: number; min_score: number; weights: Record<string, number>;
  universe: string[];
};
type Candidate = {
  ticker: string; name: string; price: number; score: number; category: string;
  entry: number; stop: number; target: number; upside_pct: number;
  downside_pct: number; reward_risk: number; shares: number; allocation: number;
  planned_loss: number; factors: Record<string, number>; data_as_of: string;
  selection_summary?: string; why_selected?: string[]; before_buy?: string[]; risk_notes?: string[];
  company_description?: string; sector?: string; data_source?: string;
  recommended_shares?: number; position_cost?: number; share_rationale?: string;
};
type LabMetrics = { periods:number; total_return_pct:number|null; annualized_return_pct:number|null; max_drawdown_pct:number|null; win_rate_pct:number|null; sharpe:number|null };
type StrategyLabResult = { method:string; static_profile:LabMetrics; adaptive_profile:LabMetrics; benchmark:LabMetrics; relative_winner:string; folds:any[]; warnings:string[]; as_of:string };
type LabHistory = { id:number; created_at:string; strategy_name:string; adaptive_return_pct:number|null; static_return_pct:number|null; benchmark_return_pct:number|null; adaptive_drawdown_pct:number|null; periods:number|null };
type OptimizationResult = { profile_name:string; weights:Record<string,number>; objective_score:number; metrics:any; valid_periods:number; profiles_tested:number; search_method:string; explanation:string[]; caveats:string[]; data_warnings:string[]; as_of:string; holdout_metrics?:any; baseline_holdout_metrics?:any; holdout_improved?:boolean; holdout_periods?:number; training_periods?:number };
type MarketDataStatus = { cached_symbols:number; cached_rows:number; queue_pending:number; queue_completed:number; queue_failed:number; current_ticker:string|null; cooldown_active:boolean; cooldown_until:string|null; worker_active:boolean; request_interval_seconds:number; batch_size?:number; fresh_intraday_quotes?:number; last_failure:string|null };
type Dashboard = {
  data_status: string; as_of: string; strategy: Strategy;
  primary: Candidate[]; alternates: Candidate[]; speculative: Candidate[];
  summary: { screened: number; qualified: number; allocated: number; reserve: number; planned_loss: number; target_profit: number };
  market_regime?: { regime: string; label: string; reason: string; volatility_20d?: number|null; return_60d?: number|null };
  effective_weights?: Record<string, number>;
  warnings: string[];
  data_exclusions?: {ticker:string;status:string;queue_status?:string;reason:string}[];
  data_exclusion_count?: number;
};
const API = (import.meta as any).env?.VITE_API_URL || "";
const defaultStrategy: Strategy = {
  name: "Two-Month Core Strategy", horizon_days: 42, capital: 10000,
  max_loss_pct: 5, target_return_pct: 5, primary_count: 5,
  alternate_count: 5, speculative_cap: 300, min_price: 5,
  min_avg_volume: 500000, max_atr_pct: 8, min_score: 55,
  weights: { momentum: 35, relative_strength: 25, quality: 0, valuation: 0, risk: 20, liquidity: 20 },
  universe: ["PG","XOM","JPM","TXRH","HUM","NVDA","JNJ","KO","CVX","MSFT","AAPL","AMZN","GOOGL","META","COST","WMT","LLY","ABBV","CAT","GE","HD","LOW","V","MA","BAC","GS","UNH","MRK","PEP","MCD","ORCL","CRM","ADBE","AVGO","AMD","CSCO","QCOM","TMO","NEE","COP","SLB","RTX","HON","UPS","FDX","DIS","NFLX","UBER","ABNB","PLTR","SOFI","HOOD","RKLB","IONQ"]
};
const money = (n:number) => n.toLocaleString("en-US",{style:"currency",currency:"USD",maximumFractionDigits:2});
const pct = (n:number) => `${n>=0?"+":""}${n.toFixed(1)}%`;
const localDateTime = (value:any) => { if(!value) return "—"; const d=new Date(value); if(Number.isNaN(d.getTime())) return String(value); return d.toLocaleString(undefined,{month:"short",day:"numeric",year:"numeric",hour:"numeric",minute:"2-digit",hour12:true}); };

function App() {
  const [tab,setTab] = useState("Recommendations");
  const [strategySection,setStrategySection] = useState<"Settings"|"Backtesting"|"Strategy Lab"|"Learning">("Settings");
  const [strategy,setStrategy] = useState<Strategy>(defaultStrategy);
  const [dashboard,setDashboard] = useState<Dashboard|null>(null);
  const [loading,setLoading] = useState(false);
  const [priceRefreshing,setPriceRefreshing] = useState(false);
  const [strategyPricesUpdatedAt,setStrategyPricesUpdatedAt] = useState<string|null>(null);
  const [message,setMessage] = useState("Connect market data to run a current screen.");
  const [tickerText,setTickerText] = useState(defaultStrategy.universe.join(", "));
  const [saved,setSaved] = useState(false);
  const [versions,setVersions] = useState<any[]>([]);
  const [backtest,setBacktest] = useState<any>(null);
  const [experimentResults,setExperimentResults] = useState<any>(null);
  const [experimentLoading,setExperimentLoading] = useState(false);
  const [rollingStudy,setRollingStudy] = useState<any>(null);
  const [rollingLoading,setRollingLoading] = useState(false);
  const [weightSweep,setWeightSweep] = useState<any>(null);
  const [weightSweepLoading,setWeightSweepLoading] = useState(false);
  const [weightSweepProgress,setWeightSweepProgress] = useState<any>(null);
  const [optimizerResult,setOptimizerResult] = useState<any>(null);
  const [optimizerLoading,setOptimizerLoading] = useState(false);
  const [optimizerProgress,setOptimizerProgress] = useState<any>(null);
  const [strategyLab,setStrategyLab] = useState<StrategyLabResult|null>(null);
  const [optimization,setOptimization] = useState<OptimizationResult|null>(null);
  const [labHistory,setLabHistory] = useState<LabHistory[]>([]);
  const [learningData,setLearningData] = useState<any>(null);
  const [error,setError] = useState("");
  const [marketDataStatus,setMarketDataStatus] = useState<MarketDataStatus|null>(null);
  const [refreshStatus,setRefreshStatus] = useState<any>(null);
  const refreshGlobalStatus=async()=>{try{const r=await fetch(`${API}/api/refresh-status`);if(r.ok)setRefreshStatus(await r.json());}catch{}};
  const [cash,setCash] = useState<any>(null);
  const [selectedStocks,setSelectedStocks] = useState<any[]>([]);
  const [cashAmount,setCashAmount] = useState("1000");
  const [cashNote,setCashNote] = useState("");
  const [cashAction,setCashAction] = useState("deposit");
  const [cashBusy,setCashBusy] = useState(false);
  const [cashChartMode,setCashChartMode] = useState<"value"|"pnl"|"unrealized"|"realized">("value");
  const [cashChartRange,setCashChartRange] = useState("ALL");
  const [universeCandidates,setUniverseCandidates] = useState<any[]>([]);
  const [universeBusy,setUniverseBusy] = useState(false);
  const [universeSelected,setUniverseSelected] = useState<string[]>([]);
  const [universeAddBusy,setUniverseAddBusy] = useState(false);
  const [universeInfo,setUniverseInfo] = useState<any>(null);
  const [universeSearch,setUniverseSearch] = useState("");
  const [universeRows,setUniverseRows] = useState<any[]>([]);
  const [universeScoresBusy,setUniverseScoresBusy] = useState(false);
  const [universeSort,setUniverseSort] = useState("score");
  const [universeFilter,setUniverseFilter] = useState("All");
  const refreshCash = async()=>{try{const r=await fetch(`${API}/api/cash`);if(r.ok)setCash(await r.json());}catch{}};
  const refreshSelected = async()=>{try{const r=await fetch(`${API}/api/strategy/stocks`);if(r.ok){const d=await r.json();setSelectedStocks(d.stocks||[]);}}catch{}};
  const requestPriceRefresh = async(tickers:string[], onProgress?:(message:string)=>void)=>{
    const symbols=[...new Set(tickers.map(t=>t.trim().toUpperCase()).filter(Boolean))];
    if(!symbols.length) return {failed:[],timedOut:false};
    onProgress?.(`Refreshing ${symbols.length} prices in one batched request…`);
    const response=await fetch(`${API}/api/market-data/refresh-prices`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({tickers:symbols})});
    const data=await response.json();
    if(!response.ok) throw new Error(data.detail||"Price refresh failed.");
    return {failed:data.failed||[],timedOut:false,completedAt:data.completed_at,detail:data.detail};
  };
  const refreshStrategyPrices=async()=>{
    if(priceRefreshing||!selectedStocks.length)return;
    setPriceRefreshing(true);setError("");
    try{
      const recommendationTickers=[...(dashboard?.primary||[]),...(dashboard?.alternates||[]),...(dashboard?.speculative||[])].map((x:any)=>x.ticker);
      const result=await requestPriceRefresh([...new Set([...selectedStocks.map(x=>x.ticker),...recommendationTickers])],setMessage);
      await refreshSelected();
      if(!result.timedOut)setStrategyPricesUpdatedAt(result.completedAt||new Date().toISOString());
      setMessage(result.failed.length?`Price refresh completed with ${result.failed.length} ticker(s) unavailable. Other quotes were updated.`:(result.detail||"Prices refreshed."));
      await refreshMarketDataStatus(); await refreshGlobalStatus();
    }catch(e:any){setError(e.message||"Price refresh failed.");}
    finally{setPriceRefreshing(false);}
  };
  const addToStrategy = async(c:Candidate)=>{try{const r=await fetch(`${API}/api/strategy/stocks`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({ticker:c.ticker,recommendation:c})});if(!r.ok)throw new Error(await r.text());const d=await r.json();setSelectedStocks(d.stocks||[]);setMessage(`${c.ticker} added to My Strategy.`);}catch(e:any){setError(e.message||"Could not add stock.");}};
  const updateSavedRecommendation = async(ticker:string,recommendation:any)=>{const r=await fetch(`${API}/api/strategy/stocks/${ticker}/recommendation`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({recommendation})});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Could not update saved recommendation.");setSelectedStocks(d.stocks||[]);setMessage(`${ticker} saved levels updated to the latest recommendation.`);};
  const removeFromStrategy = async(ticker:string)=>{try{const r=await fetch(`${API}/api/strategy/stocks/${ticker}`,{method:"DELETE"});if(r.ok){const d=await r.json();setSelectedStocks(d.stocks||[]);}}catch{}};
  const recordPurchase = async(ticker:string,shares:number,price:number)=>{const rec=[...(dashboard?.primary||[]),...(dashboard?.alternates||[]),...(dashboard?.speculative||[])].find((x:any)=>x.ticker===ticker)||selectedStocks.find((x:any)=>x.ticker===ticker)?.recommendation||{};const r=await fetch(`${API}/api/strategy/purchase`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({ticker,shares,price,entry:rec.entry??price,stop:rec.stop??null,target:rec.target??null,score:rec.score??null})});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Purchase could not be recorded.");setSelectedStocks(d.stocks||[]);setCash(d.cash);setMessage(`${ticker} purchase recorded · ${shares} shares at ${money(price)}.`);};
  const recordSale = async(ticker:string,shares:number,price:number)=>{const r=await fetch(`${API}/api/strategy/sale`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({ticker,shares,price})});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Sale could not be recorded.");setSelectedStocks(d.stocks||[]);setCash(d.cash);setMessage(`${ticker} sale recorded · ${shares} shares at ${money(price)}.`);};
  const undoPurchase = async(ticker:string,tradeId:number,shares:number,price:number)=>{if(!confirm(`Remove the purchase record for ${shares} ${ticker} at ${money(price)}? The purchase cost will be returned to strategy cash.`))return;const r=await fetch(`${API}/api/strategy/purchase/${tradeId}/undo`,{method:"POST"});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Purchase could not be removed.");setSelectedStocks(d.stocks||[]);setCash(d.cash);setMessage(`${ticker} purchase record removed and cash restored.`);};
  const submitCash = async()=>{setCashBusy(true);setError("");try{const r=await fetch(`${API}/api/cash/transaction`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:cashAction,amount:Number(cashAmount),note:cashNote})});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Cash update failed.");setCash(d);setCashNote("");setMessage("Cash ledger updated.");}catch(e:any){setError(e.message||"Cash update failed.");}finally{setCashBusy(false);}};
  const refreshMarketDataStatus = async () => { try { const r=await fetch(`${API}/api/market-data/status`); if(r.ok) setMarketDataStatus(await r.json()); } catch {} };
  const discoverUniverse = async()=>{setUniverseBusy(true);setError("");try{const query=universeSearch.trim();const r=await fetch(`${API}/api/universe/discover?limit=200${query?`&search=${encodeURIComponent(query)}`:""}`);const d=await r.json();if(!r.ok)throw new Error(d.detail||"Universe discovery failed.");const existing=new Set(strategy.universe);const fresh=(d.candidates||[]).filter((c:any)=>!existing.has(c.ticker));setUniverseCandidates(fresh);setUniverseSelected(fresh.slice(0,30).map((c:any)=>c.ticker));setUniverseInfo(d);setMessage(query?`Search found ${d.total_qualified} matching public issuers; ${fresh.length} are not already in your universe.`:`Universe discovery found ${d.total_qualified} preliminary candidates; ${fresh.length} are not already in your universe.`);}catch(e:any){setError(e.message||"Universe discovery failed.");}finally{setUniverseBusy(false);}};
  const addDiscoveredToUniverse=async()=>{
    if(universeAddBusy)return;
    const selected=[...universeSelected];
    if(!selected.length){setMessage("Select at least one stock to add.");return;}
    setUniverseAddBusy(true);setError("");
    setMessage(`Adding ${selected.length} selected stock${selected.length===1?"":"s"} to your universe…`);
    try{
      await new Promise(resolve=>window.setTimeout(resolve,250));
      const existing=new Set((strategy.universe||[]).map((t:string)=>t.toUpperCase()));
      const additions=selected.filter(t=>!existing.has(t.toUpperCase()));
      const merged=Array.from(new Set([...(strategy.universe||[]),...additions]));
      setStrategy(s=>({...s,universe:merged}));
      setTickerText(merged.join(", "));
      setSaved(false);
      setUniverseSelected([]);
      setMessage(additions.length
        ? `Added ${additions.length} stock${additions.length===1?"":"s"} to your draft universe (${merged.length} total). Save settings, then refresh recommendations or load scores to evaluate them.`
        : "All selected stocks are already in your universe.");
    }catch(e:any){
      setError(e.message||"Could not add selected stocks.");
    }finally{
      setUniverseAddBusy(false);
    }
  };

  const loadUniverseScores=async(refresh=false)=>{
    if(universeScoresBusy)return;
    setUniverseScoresBusy(true);setError("");
    try{
      const draftUniverse=Array.from(new Set(tickerText.split(/[\\s,;]+/).map((t:string)=>t.trim().toUpperCase()).filter(Boolean)));
      if(!draftUniverse.length)throw new Error("Add at least one ticker to your universe first.");
      // Persist the current editor contents before asking the backend to score.
      // The score endpoint reads the saved active strategy, not React draft state.
      const payload={...strategy,
        horizon_days:Number(strategy.horizon_days)||42,
        max_loss_pct:Number(strategy.max_loss_pct)||5,
        target_return_pct:Number(strategy.target_return_pct)||5,
        universe:draftUniverse};
      if(!saved || JSON.stringify(draftUniverse)!==JSON.stringify(strategy.universe||[])){
        setMessage("Saving the updated universe…");
        const saveResponse=await fetch(`${API}/api/strategies`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
        const savedData=await saveResponse.json();
        if(!saveResponse.ok)throw new Error(savedData.detail||"Could not save the updated universe.");
        setStrategy(savedData.strategy||payload);
        setTickerText((savedData.strategy?.universe||draftUniverse).join(", "));
        setSaved(true);
      }
      if(refresh){
        setMessage(`Refreshing prices for ${draftUniverse.length} universe stocks…`);
        for(let i=0;i<draftUniverse.length;i+=5){
          const chunk=draftUniverse.slice(i,i+5);
          await requestPriceRefresh(chunk,msg=>setMessage(msg));
        }
      }
      setMessage("Calculating universe scores…");
      const r=await fetch(`${API}/api/universe/score`,{cache:"no-store"});
      const d=await r.json();if(!r.ok)throw new Error(d.detail||"Universe scoring failed.");
      setUniverseRows(d.rows||[]);
      setMessage(`Loaded scores for ${d.rows?.length||0} universe stocks.`);
      await refreshMarketDataStatus();
    }catch(e:any){setError(e.message||"Could not load universe scores.");}
    finally{setUniverseScoresBusy(false);}
  };
  const addUniverseStock=async(row:any)=>{
    const rec=row.recommendation||{ticker:row.ticker,name:row.name||row.ticker,price:row.price||0,
      score:row.score||0,category:"Manual",entry:row.entry||row.price||0,stop:row.stop||0,target:row.target||0,
      upside_pct:row.upside_pct||0,downside_pct:row.downside_pct||0,reward_risk:row.reward_risk||0,
      shares:0,allocation:0,planned_loss:0,factors:row.factors||{},data_as_of:row.data_as_of||null,
      selection_summary:"Manually added from the full universe; not necessarily a recommendation."};
    await addToStrategy({ticker:row.ticker,...rec} as Candidate);
  };

  const load = async () => {
    setLoading(true); setError("");
    try {
      // Idempotent daily queue: tab navigation never calls this; initial load does.
      await fetch(`${API}/api/market-data/daily-refresh`,{method:"POST"});
      const r = await fetch(`${API}/api/dashboard`);
      if (!r.ok) throw new Error(await r.text());
      const d = await r.json(); setStrategy(d.strategy); setTickerText(d.strategy.universe.join(", ")); setDashboard(d);
      // Automatically discover current recommendations on page load. No manual screen action required.
      let activeStrategy=d.strategy;
      if (!(sessionStorage.getItem("atlas_auto_optimized") === "1")) {
        try {
          const opt=await fetch(`${API}/api/strategy/optimize`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy:d.strategy})});
          if(opt.ok){const result=await opt.json();if(result.weights && result.holdout_improved && (result.holdout_periods||0)>=2){activeStrategy={...d.strategy,weights:result.weights};setStrategy(activeStrategy);setOptimization(result);await fetch(`${API}/api/strategies`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(activeStrategy)});}}
          if(opt?.ok) sessionStorage.setItem("atlas_auto_optimized","1");
        } catch {}
      }
      const sr=await fetch(`${API}/api/screen`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy:activeStrategy,force_refresh:true})});
      if(sr.ok){const fresh=await sr.json();setDashboard(fresh);setMessage(`Recommendations updated · ${fresh.summary.qualified} qualified stocks · optimization applied automatically where historical data permits.`);}
      else setMessage("Showing the latest saved results. Market data may be updating or temporarily unavailable.");
      await refreshSelected(); await refreshCash(); await refreshMarketDataStatus(); await refreshGlobalStatus();
    } catch(e:any) { setError(e.message || "Unable to load Atlas."); }
    finally { setLoading(false); }
  };
  const screen = async () => {
    if(loading)return;
    setLoading(true);setError("");
    try{
      const activeUniverse=Array.from(new Set(tickerText.split(/[\\s,;]+/).map((t:string)=>t.trim().toUpperCase()).filter(Boolean)));
      if(!activeUniverse.length)throw new Error("Add at least one ticker to your universe before refreshing recommendations.");
      const payload={...strategy,
        horizon_days:Number(strategy.horizon_days)||42,
        max_loss_pct:Number(strategy.max_loss_pct)||5,
        target_return_pct:Number(strategy.target_return_pct)||5,
        universe:activeUniverse};
      if(!saved || JSON.stringify(activeUniverse)!==JSON.stringify(strategy.universe||[])){
        setMessage("Saving the updated universe before screening…");
        const saveResponse=await fetch(`${API}/api/strategies`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
        const savedData=await saveResponse.json();
        if(!saveResponse.ok)throw new Error(savedData.detail||"Could not save the updated universe.");
        setStrategy(savedData.strategy||payload);
        setTickerText((savedData.strategy?.universe||activeUniverse).join(", "));
        setSaved(true);
      }
      // Refresh the complete configured universe first, not just displayed picks.
      const priceResult=await requestPriceRefresh(activeUniverse,msg=>setMessage(`Refreshing universe prices: ${msg}`));
      const response=await fetch(`${API}/api/screen`,{
        method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({strategy:{...strategy,universe:activeUniverse},force_refresh:true})
      });
      const fresh=await response.json();
      if(!response.ok)throw new Error(fresh.detail||"Could not rerun the stock screen.");
      setDashboard(fresh);
      const failed=priceResult.failed?.length||0;
      setMessage(`Screen complete · ${fresh.summary?.screened??activeUniverse.length} stocks screened · ${fresh.summary?.qualified??0} qualified${failed?` · ${failed} price refreshes failed`:""}.`);
      await refreshSelected();await refreshCash();await refreshMarketDataStatus();await refreshGlobalStatus();
      // Refresh full-universe scores too, so newly added tickers appear without
      // requiring a second manual load action after the recommendation screen.
      if(tab==="Watchlist"){
        const scoreResponse=await fetch(`${API}/api/universe/score`);
        const scoreData=await scoreResponse.json();
        if(scoreResponse.ok)setUniverseRows(scoreData.rows||[]);
      }
    }catch(e:any){setError(e.message||"Recommendation screen failed.");}
    finally{setLoading(false);}
  };
  const saveStrategy = async () => {
    try {
      const payload={...strategy,
        horizon_days:Number(strategy.horizon_days)||42,
        max_loss_pct:Number(strategy.max_loss_pct)||5,
        target_return_pct:Number(strategy.target_return_pct)||5,
        universe:tickerText.split(/[\s,;]+/).map(x=>x.trim().toUpperCase()).filter(Boolean)};
      const r=await fetch(`${API}/api/strategies`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
      const d=await r.json(); if(!r.ok) throw new Error(d.detail||"Could not save.");
      setStrategy(d.strategy); setTickerText(d.strategy.universe.join(", ")); setSaved(true); setMessage(`Saved strategy version ${d.version}.`); await getVersions();
    } catch(e:any){setError(e.message||"Save failed.");}
  };
  const getVersions=async()=>{try{const r=await fetch(`${API}/api/strategies`);const d=await r.json();setVersions(d.versions||[]);}catch{}};
  const runBacktest=async()=>{setLoading(true);setError("");try{const r=await fetch(`${API}/api/backtest`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy})});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Backtest failed.");setBacktest(d);}catch(e:any){setError(e.message||"Backtest failed.");}finally{setLoading(false);}};
  const runOptimizer=async()=>{setOptimizerLoading(true);setError("");setOptimizerResult(null);setOptimizerProgress({status:"submitting",progress:0,total:864,percent:0,message:"Submitting historical optimizer…"});try{const r=await fetch(`${API}/api/backtest/optimizer`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy,starting_capital:5000,benchmark:"SPY"})});const raw=await r.text();let d:any;try{d=JSON.parse(raw);}catch{throw new Error(`Optimizer API returned an unreadable response (${r.status}). Check that the latest backend ZIP is deployed.`);}if(!r.ok)throw new Error(typeof d.detail==="string"?d.detail:JSON.stringify(d.detail||d));const jobId=d.job_id;if(!jobId)throw new Error("Backend did not return an optimizer job ID.");setOptimizerProgress(d);let finished=false;while(!finished){await new Promise(resolve=>setTimeout(resolve,1800));const p=await fetch(`${API}/api/backtest/optimizer/${jobId}`);const body=await p.text();let status:any;try{status=JSON.parse(body);}catch{throw new Error(`Could not read optimizer progress (${p.status}).`);}if(!p.ok)throw new Error(status.detail||"Could not retrieve optimizer progress.");setOptimizerProgress(status);if(status.status==="completed"){setOptimizerResult(status.result);finished=true;}else if(status.status==="failed"){throw new Error(status.error||"Optimizer failed in the background.");}}}catch(e:any){setError(e.message||"Optimizer failed.");}finally{setOptimizerLoading(false);}};
  const runExperiment=async()=>{setExperimentLoading(true);setError("");setExperimentResults(null);try{const r=await fetch(`${API}/api/backtest/experiment`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy,period:"2y",starting_capital:5000,benchmark:"SPY",model_variants:["original","v2","v2_regime","v2_regime_adaptive"],stop_atr_values:[1.5,2.0,2.5],target_r_values:[1.5,2.0],rebalance_days_values:[5,10],min_score_values:[strategy.min_score],min_hold_days_values:[0]})});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Experiment suite failed.");setExperimentResults(d);}catch(e:any){setError(e.message||"Experiment suite failed.");}finally{setExperimentLoading(false);}};
  const runRollingStudy=async()=>{setRollingLoading(true);setError("");setRollingStudy(null);try{const r=await fetch(`${API}/api/backtest/rolling-study`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy,starting_capital:5000,benchmark:"SPY",stop_atr:2.0,target_r:1.5,rebalance_days:5,min_hold_days:0})});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Two-month study failed.");setRollingStudy(d);}catch(e:any){setError(e.message||"Two-month study failed.");}finally{setRollingLoading(false);}};
  const runWeightSweep=async()=>{setWeightSweepLoading(true);setError("");setWeightSweep(null);setWeightSweepProgress({status:"submitting",progress:0,total:1380,message:"Submitting 60-profile weight sweep…"});try{const r=await fetch(`${API}/api/backtest/weight-sweep`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy,starting_capital:5000,benchmark:"SPY",stop_atr:2.0,target_r:1.5,rebalance_days:5,min_hold_days:0})});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Could not start weight sweep.");const jobId=d.job_id;if(!jobId)throw new Error("Backend did not return a weight-sweep job ID.");setWeightSweepProgress(d);let finished=false;while(!finished){await new Promise(resolve=>setTimeout(resolve,2000));const p=await fetch(`${API}/api/backtest/weight-sweep/${jobId}`);const status=await p.json();if(!p.ok)throw new Error(status.detail||"Could not retrieve weight-sweep progress.");setWeightSweepProgress(status);if(status.status==="completed"){setWeightSweep(status.result);finished=true;}else if(status.status==="failed"){throw new Error(status.error||"Weight sweep failed in the background.");}else if(status.status==="cancelled"){throw new Error("Weight sweep was cancelled.");}}}catch(e:any){setError(e.message||"Weight sweep failed.");}finally{setWeightSweepLoading(false);}};
  const getLabHistory=async()=>{try{const r=await fetch(`${API}/api/strategy-lab/history`);const d=await r.json();setLabHistory(d.history||[]);}catch{}};
  const getLearningData=async()=>{try{const r=await fetch(`${API}/api/learning/analytics`);if(r.ok)setLearningData(await r.json());}catch{}};
  const optimizeStrategy=async()=>{setLoading(true);setError("");try{const requestStrategy={...strategy,universe:tickerText.split(/[\s,;]+/).map(x=>x.trim().toUpperCase()).filter(Boolean)};const r=await fetch(`${API}/api/strategy/optimize`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy:requestStrategy})});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Strategy optimization failed.");setOptimization(d);}catch(e:any){setError(e.message||"Strategy optimization failed.");}finally{setLoading(false);}};
  const applyOptimization=()=>{if(!optimization)return;setStrategy(s=>({...s,weights:optimization.weights}));setSaved(false);setMessage("Optimized scoring profile applied. Save a new strategy version to keep it.");};
  const runStrategyLab=async()=>{setLoading(true);setError("");try{const requestStrategy={...strategy,universe:tickerText.split(/[\s,;]+/).map(x=>x.trim().toUpperCase()).filter(Boolean)};setStrategy(requestStrategy);const r=await fetch(`${API}/api/strategy-lab`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy:requestStrategy})});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Walk-forward validation failed.");setStrategyLab(d);await getLabHistory();}catch(e:any){setError(e.message||"Walk-forward validation failed.");}finally{setLoading(false);}};
  useEffect(()=>{load();getVersions();getLabHistory();getLearningData();refreshMarketDataStatus();refreshCash();refreshSelected();const id=window.setInterval(()=>{refreshMarketDataStatus();refreshCash();refreshSelected();},60000);return()=>window.clearInterval(id);},[]);
  useEffect(()=>{let cancelled=false;let timer:number|undefined;const poll=async(jobId:string)=>{try{const r=await fetch(`${API}/api/backtest/optimizer/${jobId}`);if(!r.ok)return;const state=await r.json();if(cancelled)return;setOptimizerProgress(state);if(state.status==="completed"){setOptimizerResult(state.result||null);setOptimizerLoading(false);return;}if(state.status==="failed"){setError(state.error||"Optimizer failed.");setOptimizerLoading(false);return;}setOptimizerLoading(true);timer=window.setTimeout(()=>poll(jobId),2000);}catch{if(!cancelled)timer=window.setTimeout(()=>poll(jobId),5000);}};fetch(`${API}/api/backtest/optimizer/active`).then(r=>r.ok?r.json():null).then(state=>{if(cancelled||!state||!state.job_id)return;setOptimizerProgress(state);if(state.status==="completed"){setOptimizerResult(state.result||null);setOptimizerLoading(false);}else if(state.status==="failed"){setError(state.error||"Optimizer failed.");setOptimizerLoading(false);}else{setOptimizerLoading(true);poll(state.job_id);}}).catch(()=>{});return()=>{cancelled=true;if(timer)window.clearTimeout(timer);};},[]);
  const nav=[["Recommendations","Recommendations",TrendingUp],["My Strategy","My Strategy",Bookmark],["Cash","Cash",Wallet],["Watchlist","Watchlist",Bookmark]] as const;
  const cashChartData=useMemo(()=>{const rows=(cash?.history||[]).map((x:any)=>({...x,stamp:new Date(x.date).getTime(),value:cashChartMode==="value"?Number(x.total_value):cashChartMode==="unrealized"?Number(x.unrealized_pnl??x.profit_loss):cashChartMode==="realized"?Number(x.realized_pnl??0):Number(x.total_pnl??x.profit_loss)})).filter((x:any)=>Number.isFinite(x.stamp)&&Number.isFinite(x.value)).sort((a:any,b:any)=>a.stamp-b.stamp);const span:Record<string,number>={"1D":1,"1W":7,"1M":30,"3M":90,"6M":180,"1Y":365};const cutoff=cashChartRange==="ALL"?-Infinity:Date.now()-(span[cashChartRange]||1)*86400000;const filtered=rows.filter((x:any)=>x.stamp>=cutoff);const buckets=new Map<number,any>();for(const row of filtered){const d=new Date(row.stamp);let bucket:number;if(cashChartRange==="1D"){bucket=new Date(d.getFullYear(),d.getMonth(),d.getDate(),d.getHours()).getTime();}else if(cashChartRange==="3M"||cashChartRange==="6M"||cashChartRange==="1Y"||cashChartRange==="ALL"){const day=new Date(d.getFullYear(),d.getMonth(),d.getDate());const weekday=day.getDay();day.setDate(day.getDate()-weekday);bucket=day.getTime();}else{bucket=new Date(d.getFullYear(),d.getMonth(),d.getDate()).getTime();}buckets.set(bucket,{...row,stamp:bucket});}return [...buckets.values()];},[cash?.history,cashChartMode,cashChartRange]);
  const update=(key:keyof Strategy,value:any)=>{setStrategy(s=>({...s,[key]:value}));setSaved(false);};
  return <div className="shell">
    <aside className="sidebar">
      <div className="brand"><div className="brandIcon"><img src="/atlas-icon-512.png" alt="Atlas logo" /></div><div><b>ATLAS</b><small>QUANTITATIVE INVESTING</small></div></div>
      <div className="workspace"><span className="liveDot"/> PERSONAL WORKSPACE <ChevronDown size={13}/></div>
      <div className="navLabel">WORKSPACE</div>
      <nav>{nav.map(([name,target,Icon])=><button key={name} className={`navItem ${tab===target?"active":""}`} onClick={()=>setTab(target)}><Icon size={17}/>{name}</button>)}</nav>
      <div className="sideBottom"><div className="statusCard"><Database size={17}/><div><b>Rules engine</b><small>No AI or Ollama required</small></div><Check size={15}/></div><small className="muted">Atlas v0.5 · No trade execution</small></div>
    </aside>
    <main className="main">
      <header className="topbar"><div>Workspace <span>/</span> <b>{tab}</b></div><div className="topRight"><span className="statusPill"><i/> RULE-BASED ENGINE</span><button className={`iconButton ${tab==="Strategy Settings"?"active":""}`} aria-label="Settings" title="Settings" onClick={()=>setTab("Strategy Settings")}><Settings size={18}/></button><button className="iconButton" onClick={load} aria-label="Refresh"><RefreshCw size={17}/></button></div></header>
      <div className="content">
        <div className="pageHead"><div><div className="eyebrow">QUANTITATIVE INVESTMENT WORKSPACE</div><h1>{tab==="Recommendations"?"Stock recommendations":tab==="Strategy Settings"?"Settings":tab}</h1><p>Transparent screening, measurable risk, and updateable strategy rules.</p></div>{tab==="Watchlist"&&<button className="primaryButton" onClick={screen} disabled={loading}><RefreshCw size={16}/>{loading?"Updating…":"Refresh recommendations"}</button>}</div>
        <div className="refreshStatus"><i/>{loading?"Refreshing recommendations…":marketDataStatus?.worker_active?"Updating market prices…":marketDataStatus?.queue_pending?`${marketDataStatus.queue_pending} price updates queued`:"Recommendations refresh"} · Last successful refresh: {refreshStatus?.recommendations_updated_at?localDateTime(refreshStatus.recommendations_updated_at):"Not recorded yet"}</div>
        {error&&<div className="error"><CircleAlert size={16}/>{error}</div>}
        {tab==="Recommendations"&&<Recommendations dashboard={dashboard} loading={priceRefreshing} onRefresh={refreshStrategyPrices} selected={selectedStocks} onAdd={addToStrategy} refreshStatus={refreshStatus}/>}
        {tab==="My Strategy"&&<MyStrategy stocks={selectedStocks} latestRecommendations={[...(dashboard?.primary||[]),...(dashboard?.alternates||[]),...(dashboard?.speculative||[])]} onUpdateRecommendation={updateSavedRecommendation} onRemove={removeFromStrategy} onPurchase={recordPurchase} onSale={recordSale} onUndoPurchase={undoPurchase} onRefreshPrices={refreshStrategyPrices} refreshingPrices={priceRefreshing} pricesUpdatedAt={strategyPricesUpdatedAt}/> }
        {tab==="Cash"&&<section className="panel settings"><div className="sectionTitle"><div><div className="eyebrow">STRATEGY CAPITAL</div><h2>Cash management</h2></div><Wallet size={19}/></div>
          <div className="accountChartPanel"><div className="accountChartHead"><div><h3>Account value over time</h3><p>{cashChartMode==="value"?"Cash plus the latest market value of recorded holdings.":cashChartMode==="unrealized"?"Open-position gains and losses versus their purchase cost.":cashChartMode==="realized"?"Gains and losses locked in from completed sales.":"Realized plus unrealized investment profit/loss."}</p></div><div className="chartToggle" role="group" aria-label="Chart metric"><button className={cashChartMode==="value"?"active":""} onClick={()=>setCashChartMode("value")}>Total value</button><button className={cashChartMode==="pnl"?"active":""} onClick={()=>setCashChartMode("pnl")}>Total P/L</button><button className={cashChartMode==="unrealized"?"active":""} onClick={()=>setCashChartMode("unrealized")}>Unrealized</button><button className={cashChartMode==="realized"?"active":""} onClick={()=>setCashChartMode("realized")}>Realized</button></div></div><div className="chartRange" role="group" aria-label="Chart timeframe">{["1D","1W","1M","3M","6M","1Y","ALL"].map(r=><button key={r} className={cashChartRange===r?"active":""} onClick={()=>setCashChartRange(r)}>{r}</button>)}</div>{cashChartData.length>0?<div className="accountChart"><ResponsiveContainer width="100%" height="100%"><LineChart data={cashChartData} margin={{top:8,right:12,left:2,bottom:0}}><CartesianGrid stroke="#243542" strokeDasharray="3 3" vertical={false}/><XAxis dataKey="stamp" type="number" scale="time" domain={["dataMin","dataMax"]} tickFormatter={(v)=>cashChartRange==="1D"?new Date(v).toLocaleString(undefined,{hour:"numeric"}):new Date(v).toLocaleDateString(undefined,{month:"short",day:"numeric"})} tick={{fill:"#8395a5",fontSize:10}} axisLine={false} tickLine={false}/><YAxis width={68} tickFormatter={(v)=>`$${Number(v).toLocaleString("en-US",{maximumFractionDigits:0})}`} tick={{fill:"#8395a5",fontSize:10}} axisLine={false} tickLine={false}/><Tooltip labelFormatter={(v)=>new Date(Number(v)).toLocaleString()} formatter={(v:any)=>[money(Number(v)),cashChartMode==="value"?"Total value":"Profit / loss"]} contentStyle={{background:"#101b25",border:"1px solid #304352",borderRadius:8,color:"#e8eef4"}}/><Line type="monotone" dataKey="value" stroke="#43c99a" strokeWidth={2.5} dot={false} activeDot={{r:4}}/></LineChart></ResponsiveContainer></div>:<div className="accountChartEmpty">Your account history will build as Atlas records periodic account snapshots. Existing cash ledger entries are preserved; historical holdings values cannot be reconstructed before snapshots began.</div>}<div className="accountChartFoot">{cashChartData.length} chart points · 1D shown hourly · 1W/1M daily · 3M+ weekly</div></div>
          <div className="metricsGrid"><Metric label="TOTAL STRATEGY CASH" value={money(cash?.total_cash??10000)}/><Metric label="AVAILABLE TO INVEST" value={money(cash?.available_cash??10000)}/><Metric label="RESERVED CASH" value={money(cash?.reserved_cash??0)}/><Metric label="LAST CASH UPDATE" value={cash?.updated_at?new Date(cash.updated_at).toLocaleDateString():"Opening balance"}/></div>
          <div className="subsection"><h3>Record a cash movement</h3><p>Deposit adds money, withdrawal removes available cash, reserve moves available cash into your protected reserve, and release makes reserved cash available again.</p>
            <div className="settingsGrid"><Field label="Cash action"><select value={cashAction} onChange={e=>setCashAction(e.target.value)}><option value="deposit">Add cash / deposit</option><option value="withdrawal">Remove cash / withdrawal</option><option value="reserve">Move cash to reserve</option><option value="release">Release reserve to available cash</option></select></Field><Field label="Amount ($)"><input type="number" min="0.01" step="0.01" value={cashAmount} onChange={e=>setCashAmount(e.target.value)}/></Field><Field label="Note (optional)"><input value={cashNote} onChange={e=>setCashNote(e.target.value)} placeholder="e.g. Monthly contribution"/></Field></div>
            <div className="settingsActions"><button className="primaryButton" onClick={submitCash} disabled={cashBusy||!(Number(cashAmount)>0)}>{cashBusy?"Saving…":"Record cash movement"}</button></div>
          </div>
          <div className="subsection"><h3>Cash activity</h3>{cash?.transactions?.length?cash.transactions.map((t:any)=><div className="versionRow" key={t.id}><span><b>{t.action.replace(/_/g," ").replace(/^./, (x:string)=>x.toUpperCase())} · {money(t.amount)}</b><small>{new Date(t.created_at).toLocaleString()} {t.note?`· ${t.note}`:""}</small></span><span><b>{money(t.total_after-t.reserved_after)} available</b><small>{money(t.reserved_after)} reserved</small></span></div>):<p className="muted">Loading cash history…</p>}</div>
          <div className="riskNote"><ShieldCheck size={16}/>Cash movements are separate from stock purchases. Available cash will be reduced by purchases when trade tracking is enabled; reserves cannot be allocated to recommendations.</div>
        </section>}
        {tab==="Strategy Settings"&&<div className="strategySubnav">{(["Settings","Backtesting","Learning"] as const).map(section=><button key={section} className={strategySection===section?"active":""} onClick={()=>setStrategySection(section)}>{section}</button>)}</div>}
        {tab==="Strategy Settings"&&strategySection==="Settings"&&<section className="panel settings">
          <div className="sectionTitle"><div><div className="eyebrow">YOUR INVESTMENT RULES</div><h2>Strategy settings</h2><p>Just three settings. Atlas automatically optimizes the scoring model and applies it when data supports it.</p></div></div>
          <div className="settingsGrid">
            <Field label="Investment window (trading days)"><input type="number" min="5" max="252" value={strategy.horizon_days??""} onChange={e=>update("horizon_days",e.target.value===""?"":Number(e.target.value))}/></Field>
            <Field label="Planned maximum loss (%)"><input type="number" min="0.5" max="30" step="0.5" value={strategy.max_loss_pct??""} onChange={e=>update("max_loss_pct",e.target.value===""?"":Number(e.target.value))}/></Field>
            <Field label="Target return (%)"><input type="number" min="1" max="100" step="0.5" value={strategy.target_return_pct??""} onChange={e=>update("target_return_pct",e.target.value===""?"":Number(e.target.value))}/></Field>
          </div>
          <div className="riskNote"><ShieldCheck size={16}/>Optimization is automatic. Your investment window, planned loss and target return guide recommendations and position sizing. Changes apply to new recommendations; existing positions are never silently changed.</div>
          <div className="settingsActions"><button className="primaryButton" onClick={async()=>{setLoading(true);try{const universe=tickerText.split(/[\s,;]+/).map(x=>x.trim().toUpperCase()).filter(Boolean);let next={...strategy,universe};const opt=await fetch(`${API}/api/strategy/optimize`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy:next})});if(opt.ok){const result=await opt.json();if(result.weights && result.holdout_improved && (result.holdout_periods||0)>=2){next={...next,weights:result.weights};setOptimization(result);}}const r=await fetch(`${API}/api/strategies`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(next)});if(!r.ok)throw new Error(await r.text());setStrategy(next);setSaved(true);setMessage("Settings saved; automatic optimization applied where historical data permits.");}catch(e:any){setError(e.message||"Could not save settings.");}finally{setLoading(false);}await screen();}} disabled={loading}>Save settings</button></div>
        </section>}
        {tab==="Strategy Settings"&&strategySection==="Backtesting"&&<section className="panel settings">
          <div className="sectionTitle"><div><div className="eyebrow">HISTORICAL PORTFOLIO SIMULATION</div><h2>Backtesting</h2><p>Test the saved Atlas rules against historical daily market data. Default test: two years, $5,000 starting capital, compared with SPY.</p></div><button className="primaryButton" onClick={runBacktest} disabled={loading}>{loading?"Running backtest…":"Run backtest"}</button></div>
          {backtest&&<><div className="metricsGrid">
            <Metric label="ENDING VALUE" value={`$${Number(backtest.ending_value||0).toLocaleString(undefined,{maximumFractionDigits:2})}`}/>
            <Metric label="TOTAL RETURN" value={`${backtest.total_return_pct}%`}/>
            <Metric label="ANNUALIZED RETURN" value={`${backtest.annualized_return_pct}%`}/>
            <Metric label="MAX DRAWDOWN" value={`${backtest.max_drawdown_pct}%`}/>
            <Metric label="CLOSED TRADES" value={String(backtest.closed_trades??0)}/>
            <Metric label="WIN RATE" value={backtest.win_rate_pct==null?"—":`${backtest.win_rate_pct}%`}/>
            <Metric label="PROFIT FACTOR" value={backtest.profit_factor==null?"—":String(backtest.profit_factor)}/>
            <Metric label="SHARPE" value={backtest.sharpe==null?"—":String(backtest.sharpe)}/>
            <Metric label="REALIZED P/L" value={`$${Number(backtest.realized_pnl||0).toFixed(2)}`}/>
            <Metric label="UNREALIZED P/L" value={`$${Number(backtest.unrealized_pnl||0).toFixed(2)}`}/>
          </div>
          {backtest.benchmark_result&&<div className="riskNote">{backtest.benchmark_result.ticker} buy-and-hold: {backtest.benchmark_result.buy_hold_return_pct}% · ending value ${Number(backtest.benchmark_result.ending_value).toLocaleString(undefined,{maximumFractionDigits:2})}.</div>}
          {backtest.diagnostics&&<div className="subsection"><h3>Why did Atlas perform this way?</h3>
            <p className="muted">These diagnostics describe this exact run. They are descriptive, not proof that changing a rule will improve future results.</p>
            <div className="metricsGrid">
              <Metric label="REBALANCE EXITS" value={String(backtest.diagnostics.rebalance?.rebalance_exits??0)}/>
              <Metric label="CLOSED TRADES FROM REBALANCING" value={backtest.diagnostics.rebalance?.rebalance_share_pct==null?"—":`${backtest.diagnostics.rebalance.rebalance_share_pct}%`}/>
              <Metric label="STOPS REVIEWED" value={String(backtest.diagnostics.stop_review?.stopped_trades_reviewed??0)}/>
              <Metric label="STOP EXITS FOLLOWED BY +3%" value={backtest.diagnostics.stop_review?.recovered_3pct_pct==null?"—":`${backtest.diagnostics.stop_review.recovered_3pct_pct}%`}/>
            </div>
            <h3>Performance by stock</h3><div className="tableWrap"><table><thead><tr><th>Ticker</th><th>Trades</th><th>Win rate</th><th>Realized P/L</th><th>Avg. return</th><th>Profit factor</th></tr></thead><tbody>{(backtest.diagnostics.by_ticker||[]).map((x:any)=><tr key={x.ticker}><td>{x.ticker}</td><td>{x.trades}</td><td>{x.win_rate_pct==null?"—":`${x.win_rate_pct}%`}</td><td>${Number(x.realized_pnl).toFixed(2)}</td><td>{x.average_return_pct}%</td><td>{x.profit_factor??"—"}</td></tr>)}</tbody></table></div>
            <h3>Entry Quality Analysis</h3><p className="muted">Shows which entry-score bands and market environments produced better closed-trade outcomes. Results include modeled execution costs. Small groups are directional only.</p>
            <h4>Results by entry score</h4><div className="tableWrap"><table><thead><tr><th>Entry score</th><th>Trades</th><th>Win rate</th><th>Realized P/L</th><th>Avg. return</th><th>Profit factor</th></tr></thead><tbody>{(backtest.diagnostics.entry_quality?.by_score_band||[]).map((x:any)=><tr key={x.group}><td>{x.group}</td><td>{x.trades}</td><td>{x.win_rate_pct==null?"—":`${x.win_rate_pct}%`}</td><td>${Number(x.realized_pnl||0).toFixed(2)}</td><td>{x.average_return_pct}%</td><td>{x.profit_factor??"—"}</td></tr>)}</tbody></table></div>
            <h4>Results by market regime at entry</h4><div className="tableWrap"><table><thead><tr><th>Regime</th><th>Trades</th><th>Win rate</th><th>Realized P/L</th><th>Avg. return</th><th>Profit factor</th></tr></thead><tbody>{(backtest.diagnostics.entry_quality?.by_market_regime||[]).map((x:any)=><tr key={x.group}><td>{x.group}</td><td>{x.trades}</td><td>{x.win_rate_pct==null?"—":`${x.win_rate_pct}%`}</td><td>${Number(x.realized_pnl||0).toFixed(2)}</td><td>{x.average_return_pct}%</td><td>{x.profit_factor??"—"}</td></tr>)}</tbody></table></div>
            <h4>Factor contribution review</h4><p className="muted">Compares the average factor percentile at entry for winners versus losers, then compares trades in the top and bottom thirds of each factor. This is association, not causal attribution.</p><div className="tableWrap"><table><thead><tr><th>Factor</th><th>Avg. score · winners</th><th>Avg. score · losers</th><th>Top-third trades</th><th>Top-third win rate</th><th>Top-third P/L</th><th>Bottom-third win rate</th><th>Bottom-third P/L</th></tr></thead><tbody>{(backtest.diagnostics.entry_quality?.factor_comparison||[]).map((x:any)=><tr key={x.factor}><td>{String(x.factor).replaceAll("_"," ")}</td><td>{x.avg_entry_score_winners??"—"}</td><td>{x.avg_entry_score_losers??"—"}</td><td>{x.high_bucket?.trades??0}</td><td>{x.high_bucket?.win_rate_pct==null?"—":`${x.high_bucket.win_rate_pct}%`}</td><td>${Number(x.high_bucket?.realized_pnl||0).toFixed(2)}</td><td>{x.low_bucket?.win_rate_pct==null?"—":`${x.low_bucket.win_rate_pct}%`}</td><td>${Number(x.low_bucket?.realized_pnl||0).toFixed(2)}</td></tr>)}</tbody></table></div>
            <p className="muted">{backtest.diagnostics.entry_quality?.method}</p>
            <h3>Performance by exit reason</h3><div className="tableWrap"><table><thead><tr><th>Exit reason</th><th>Trades</th><th>Win rate</th><th>Realized P/L</th><th>Avg. return</th></tr></thead><tbody>{(backtest.diagnostics.by_exit_reason||[]).map((x:any)=><tr key={x.reason}><td>{x.reason}</td><td>{x.trades}</td><td>{x.win_rate_pct==null?"—":`${x.win_rate_pct}%`}</td><td>${Number(x.realized_pnl).toFixed(2)}</td><td>{x.average_return_pct}%</td></tr>)}</tbody></table></div>
            <h3>Chronological holdout check</h3><p className="muted">{backtest.diagnostics.out_of_sample?.method}</p><div className="metricsGrid"><Metric label="DEVELOPMENT RETURN · FIRST 70%" value={backtest.diagnostics.out_of_sample?.development?.return_pct==null?"—":`${backtest.diagnostics.out_of_sample.development.return_pct}%`}/><Metric label="HOLDOUT RETURN · LAST 30%" value={backtest.diagnostics.out_of_sample?.holdout?.return_pct==null?"—":`${backtest.diagnostics.out_of_sample.holdout.return_pct}%`}/><Metric label="DEVELOPMENT MAX DRAWDOWN" value={backtest.diagnostics.out_of_sample?.development?.max_drawdown_pct==null?"—":`${backtest.diagnostics.out_of_sample.development.max_drawdown_pct}%`}/><Metric label="HOLDOUT MAX DRAWDOWN" value={backtest.diagnostics.out_of_sample?.holdout?.max_drawdown_pct==null?"—":`${backtest.diagnostics.out_of_sample.holdout.max_drawdown_pct}%`}/></div>
            <h3>After-stop price review</h3><p className="muted">Checks the next 20 sessions after stop exits. A later recovery does not necessarily mean the stop was incorrect; this is a review aid only.</p><div className="tableWrap"><table><thead><tr><th>Date</th><th>Ticker</th><th>Exit</th><th>Max upside after stop</th><th>Max downside after stop</th></tr></thead><tbody>{(backtest.diagnostics.stop_review?.examples||[]).map((x:any,i:number)=><tr key={`${x.date}-${x.ticker}-${i}`}><td>{x.date}</td><td>{x.ticker}</td><td>${x.exit_price}</td><td>{x.max_upside_next_20d_pct}%</td><td>{x.max_downside_next_20d_pct}%</td></tr>)}</tbody></table></div>
          </div>}
          <div className="subsection"><h3>Equity history</h3><div className="tableWrap"><table><thead><tr><th>Date</th><th>Account value</th><th>Cash</th><th>Holdings</th></tr></thead><tbody>{(backtest.equity_curve||[]).filter((_:any,i:number,a:any[])=>i===0||i===a.length-1||i%20===0).map((x:any)=><tr key={x.date}><td>{x.date}</td><td>${Number(x.equity).toFixed(2)}</td><td>${Number(x.cash).toFixed(2)}</td><td>${Number(x.holdings).toFixed(2)}</td></tr>)}</tbody></table></div></div>
          <div className="subsection"><h3>Trade history</h3><div className="tableWrap"><table><thead><tr><th>Date</th><th>Ticker</th><th>Action</th><th>Shares</th><th>Price</th><th>Reason</th><th>Realized P/L</th></tr></thead><tbody>{(backtest.trade_log||[]).map((x:any,i:number)=><tr key={i}><td>{x.date}</td><td>{x.ticker}</td><td>{x.action}</td><td>{x.shares}</td><td>${x.price}</td><td>{x.reason}</td><td>{x.realized_pnl==null?"—":`$${x.realized_pnl}`}</td></tr>)}</tbody></table></div></div>
          {(backtest.warnings||[]).map((w:string,i:number)=><p className="muted" key={i}>{w}</p>)}</>}
          <div className="subsection experimenter">
            <div className="sectionTitle"><div><div className="eyebrow">UNIFIED HISTORICAL OPTIMIZATION</div><h2>Two-Month Strategy Optimizer</h2><p>One test engine evaluates the latest two years in consecutive two-month windows. It varies ATR stop distance, profit-target R multiple and six factor-weight profiles.</p></div><button className="primaryButton" onClick={runOptimizer} disabled={optimizerLoading}>{optimizerLoading?"Optimizing historical windows…":"Run unified optimizer"}</button></div>
            <div className="riskNote">Entry threshold is fixed at score 60 or higher. Positions stay open until the stop loss, profit target or end of the two-month window; they are not sold simply because a rebalance or time limit occurs. Stop is assumed first when both levels are touched on the same daily bar.</div>
            {optimizerProgress&&<div className="riskNote optimizerProgress"><div style={{display:"flex",justifyContent:"space-between",gap:12,alignItems:"center"}}><b>{optimizerProgress.message||"Optimizer status"}</b><b>{Number(optimizerProgress.percent??0).toFixed(1)}%</b></div><div style={{height:9,background:"rgba(148,163,184,.18)",borderRadius:99,overflow:"hidden",marginTop:10}}><div style={{height:"100%",width:`${Math.max(0,Math.min(100,Number(optimizerProgress.percent??0)))}%`,background:"var(--accent,#58a6ff)",transition:"width .25s ease"}}/></div><small className="muted">{optimizerProgress.status==="completed"?"Completed":optimizerProgress.status==="failed"?"Failed":`Simulation ${optimizerProgress.progress??0} of ${optimizerProgress.total??864}`} {optimizerProgress.current_window?` · Window ${optimizerProgress.current_window} · Profile ${optimizerProgress.current_profile??"—"}`:""}</small></div>}
            {optimizerResult&&<>
              <div className="metricsGrid"><Metric label="VALID SIMULATIONS" value={String(optimizerResult.valid_simulations??0)}/><Metric label="TWO-MONTH WINDOWS" value={String(optimizerResult.window_count??0)}/><Metric label="WEIGHT PROFILES" value={String(optimizerResult.profiles_tested??0)}/><Metric label="MINIMUM SCORE" value={String(optimizerResult.minimum_score??60)}/></div>
              {optimizerResult.best&&<div className="riskNote"><b>Highest training score · Profile {optimizerResult.best.profile_id}</b> · Stop {optimizerResult.best.stop_atr} ATR · Target {optimizerResult.best.target_r}R · Training excess {optimizerResult.best.training_avg_excess_pp} pp · Holdout excess {optimizerResult.best.holdout_avg_excess_pp??"—"} pp. Training rank is not treated as the recommended strategy.</div>}
              {optimizerResult.best_reliable&&<div className={`reliabilityPanel ${optimizerResult.best_reliable.reliability_grade==="Strong"?"reliabilityStrong":optimizerResult.best_reliable.reliability_grade==="Weak"?"reliabilityWeak":""}`}><div className="reliabilityHead"><div><small>STRATEGY RELIABILITY · HOLDOUT-ONLY</small><h3>{optimizerResult.best_reliable.reliability_grade} · {optimizerResult.best_reliable.reliability_score}/100</h3></div><span>Profile {optimizerResult.best_reliable.profile_id}</span></div><p>Stop {optimizerResult.best_reliable.stop_atr} ATR · Target {optimizerResult.best_reliable.target_r}R · Holdout excess {optimizerResult.best_reliable.holdout_avg_excess_pp} pp · Beat SPY {optimizerResult.best_reliable.holdout_beat_spy_pct}% · Average holdout drawdown {optimizerResult.best_reliable.holdout_avg_drawdown_pct}% · Worst holdout window {optimizerResult.best_reliable.holdout_worst_excess_pp} pp.</p><b>{optimizerResult.best_reliable.holdout_avg_excess_pp>0&&optimizerResult.best_reliable.holdout_beat_spy_pct>=60?"More robust candidate for further paper testing":"No configuration has established reliable holdout outperformance; do not auto-apply these weights."}</b></div>}
              <h3>Top configurations · training rank</h3><div className="optimizerCardList">{(optimizerResult.rankings||[]).slice(0,20).map((x:any,i:number)=><div className="optimizerConfigCard" key={`${x.profile_id}-${x.stop_atr}-${x.target_r}`}><div className="optimizerConfigHead"><b>#{i+1} · Profile {x.profile_id}</b><span>{x.stop_atr} ATR stop · {x.target_r}R target</span></div><div className="optimizerConfigMetrics"><div><small>TRAIN EXCESS</small><b>{x.training_avg_excess_pp} pp</b></div><div><small>TRAIN BEAT SPY</small><b>{x.training_beat_spy_pct}%</b></div><div><small>HOLDOUT EXCESS</small><b className={Number(x.holdout_avg_excess_pp)<0?"negativeValue":""}>{x.holdout_avg_excess_pp??"—"} pp</b></div><div><small>HOLDOUT BEAT SPY</small><b>{x.holdout_beat_spy_pct??"—"}%</b></div><div><small>RELIABILITY</small><b>{x.reliability_score==null?"—":`${x.reliability_score}/100 · ${x.reliability_grade}`}</b></div><div><small>HOLDOUT AVG DD</small><b>{x.holdout_avg_drawdown_pct??"—"}%</b></div></div></div>)}</div>
              {optimizerResult.best_reliable&&(()=>{const chosen=(optimizerResult.results||[]).filter((x:any)=>x.profile_id===optimizerResult.best_reliable.profile_id&&x.stop_atr===optimizerResult.best_reliable.stop_atr&&x.target_r===optimizerResult.best_reliable.target_r&&x.window>(optimizerResult.training_windows||0));const stats=chosen.map((x:any)=>x.trade_stats||{});const total=(k:string)=>stats.reduce((a:any,b:any)=>a+Number(b[k]||0),0);const n=total("closed");const wins=total("wins");const losers=total("losses");const avg=(k:string)=>n?stats.reduce((a:any,b:any)=>a+Number(b[k]||0)*Number(b.closed||0),0)/n:0;return <><h3>Holdout trade quality · selected configuration</h3><div className="metricsGrid"><Metric label="CLOSED HOLDOUT TRADES" value={String(n)}/><Metric label="TRADE WIN RATE" value={n?`${(wins/n*100).toFixed(1)}%`:"—"}/><Metric label="AVERAGE WINNER" value={wins?`$${(stats.reduce((a:any,b:any)=>a+Number(b.average_winner_pnl||0)*Number(b.wins||0),0)/wins).toFixed(2)}`:"—"}/><Metric label="AVERAGE LOSER" value={losers?`$${(stats.reduce((a:any,b:any)=>a+Number(b.average_loser_pnl||0)*Number(b.losses||0),0)/losers).toFixed(2)}`:"—"}/><Metric label="AVG HOLDING PERIOD" value={n?`${avg("average_holding_days").toFixed(1)} sessions`:"—"}/><Metric label="STOP / TARGET EXITS" value={`${total("stop_exits")} / ${total("target_exits")}`}/></div><p className="muted">Trade outcomes include 10 bps modeled slippage on each side and zero per-share commission. The test still excludes taxes and dividend cash flows.</p></>;})()}
              <h3>Factor weights · most reliable configuration</h3><div className="weightVector"><small>MOMENTUM / RELATIVE STRENGTH / TREND / RISK / LIQUIDITY / VOLUME</small><b>{["momentum","relative_strength","trend_quality","risk","liquidity","volume_confirmation"].map(k=>optimizerResult.best_reliable?.weights?.[k]??0).join(" / ")}</b></div>
              <h3>Two-month window results · most reliable configuration</h3><div className="optimizerWindowList">{(optimizerResult.results||[]).filter((x:any)=>x.profile_id===optimizerResult.best_reliable?.profile_id&&x.stop_atr===optimizerResult.best_reliable?.stop_atr&&x.target_r===optimizerResult.best_reliable?.target_r).map((x:any)=><div className="optimizerWindowCard" key={x.window}><div className="optimizerConfigHead"><b>Window {x.window}</b><span>{x.start} – {x.end}</span></div><div className="optimizerConfigMetrics"><div><small>ATLAS</small><b>{x.return_pct}%</b></div><div><small>SPY</small><b>{x.spy_return_pct??"—"}%</b></div><div><small>EXCESS</small><b className={Number(x.excess_vs_spy_pp)<0?"negativeValue":""}>{x.excess_vs_spy_pp} pp</b></div><div><small>MAX DRAWDOWN</small><b>{x.max_drawdown_pct}%</b></div><div><small>CLOSED TRADES</small><b>{x.closed_trades}</b></div><div><small>WEIGHT PROFILE</small><b>{x.profile_id}</b></div></div></div>)}</div>
              <p className="muted">Reliability score is a holdout-only diagnostic: average excess return (40 points), percentage of windows beating SPY (30), average drawdown (20), and worst-window consistency (10). It is a comparison aid, not a forecast or proof of future performance.</p>
              <p className="muted">{optimizerResult.methodology}</p>{(optimizerResult.warnings||[]).map((w:string,i:number)=><p className="muted" key={i}>{w}</p>)}
            </>}
          </div>
          {!backtest&&<p className="muted">Run a test to generate portfolio returns, benchmark comparison, drawdown, trade statistics and the full trade ledger.</p>}
        </section>}
        {tab==="Strategy Settings"&&strategySection==="Learning"&&<section className="panel settings">
          <div className="sectionTitle"><div><div className="eyebrow">MODEL FEEDBACK LOOP</div><h2>Prediction accuracy</h2><p>Atlas records recommendation snapshots and evaluates their forward performance as enough market data becomes available.</p></div><button className="secondaryButton" onClick={getLearningData}>Refresh metrics</button></div>
          {learningData&&<><div className="metricsGrid">
            <Metric label="SAVED PREDICTIONS" value={String(learningData.snapshots??0)}/>
            <Metric label="MATURE 21-DAY" value={String(learningData.mature_21d??0)}/>
            <Metric label="MATURE 42-DAY" value={String(learningData.mature_42d??0)}/>
            <Metric label="MATURE 63-DAY" value={String(learningData.mature_63d??0)}/>
          </div><div className="subsection"><h3>Forward performance by holding period</h3>{[["21","21 trading days"],["42","42 trading days"],["63","63 trading days"]].map(([key,label])=>{const h=learningData.horizons?.[key]||{};return <div className="versionRow" key={key}><span><b>{label}</b><small>{h.sample_size||0} completed predictions · Win rate {h.win_rate_pct==null?"—":`${h.win_rate_pct}%`}</small></span><b>{h.average_return_pct==null?"—":pct(h.average_return_pct)}</b></div>;})}</div>
          <div className="subsection"><h3>42-day results by original score</h3>{(learningData.score_buckets||[]).map((b:any)=><div className="versionRow" key={b.range}><span><b>{b.range} score</b><small>{b.count} completed predictions · Win rate {b.win_rate_42d_pct==null?"—":`${b.win_rate_42d_pct}%`}</small></span><b>{b.average_return_42d_pct==null?"—":pct(b.average_return_42d_pct)}</b></div>)}</div>
          <p className="muted">{learningData.method}</p>{(learningData.warnings||[]).map((w:string,i:number)=><p className="muted" key={i}>{w}</p>)}</>}
          {!learningData&&<p className="muted">No prediction analytics are available yet. Run a fresh stock screen to begin saving prediction snapshots.</p>}
          <div className="subsection"><h3>Adaptive weight validation</h3><p className="muted">Atlas searches candidate factor weights using earlier historical periods, then tests the winner on later periods that were not used to choose it.</p><button className="primaryButton" onClick={optimizeStrategy} disabled={loading}>{loading?"Testing weights…":"Run train / holdout weight test"}</button>
            {optimization&&<><div className="versionRow"><span><b>Independent holdout comparison</b><small>{optimization.holdout_periods??0} later periods · training {optimization.training_periods??0} periods</small></span><b>{optimization.holdout_improved?"Improved":"Did not improve"}</b></div>
              <div className="versionRow"><span><b>Optimized profile holdout</b><small>Return {optimization.holdout_metrics?.total_return_pct==null?"—":pct(optimization.holdout_metrics.total_return_pct)} · Win rate {optimization.holdout_metrics?.win_rate_pct==null?"—":`${optimization.holdout_metrics.win_rate_pct}%`}</small></span></div>
              <div className="versionRow"><span><b>Current weights holdout</b><small>Return {optimization.baseline_holdout_metrics?.total_return_pct==null?"—":pct(optimization.baseline_holdout_metrics.total_return_pct)} · Win rate {optimization.baseline_holdout_metrics?.win_rate_pct==null?"—":`${optimization.baseline_holdout_metrics.win_rate_pct}%`}</small></span></div>
              {optimization.holdout_improved&&<button className="secondaryButton" onClick={applyOptimization}>Apply validated weights</button>}
              {optimization.caveats?.map((w,i)=><p className="muted" key={i}>{w}</p>)}
            </>}
          </div>
        </section>}
        {tab==="Watchlist"&&<><section className="panel settings"><div className="sectionTitle"><div><div className="eyebrow">FREE STOCK DISCOVERY</div><h2>Auto-build your universe</h2><p>Discover U.S.-listed companies or search directly by ticker and company name. Free public sources only.</p></div><button className="primaryButton" onClick={discoverUniverse} disabled={universeBusy}><RefreshCw size={15}/>{universeBusy?"Discovering…":"Discover candidates"}</button></div><div className="discoverySearch"><input value={universeSearch} onChange={e=>setUniverseSearch(e.target.value)} onKeyDown={e=>{if(e.key==="Enter")discoverUniverse();}} placeholder="Search ticker or company name (e.g. NVDA or NVIDIA)"/><button className="secondaryButton" onClick={discoverUniverse} disabled={universeBusy}>{universeBusy?"Searching…":"Search"}</button>{universeSearch.trim()&&<button className="secondaryButton small" onClick={()=>{setUniverseSearch("");setUniverseCandidates([]);setUniverseInfo(null);}}>Clear</button>}</div><div className="universeCriteria"><span>U.S. listed</span><span>Price ≥ $5</span><span>Market cap ≥ $300M</span><span>Daily volume ≥ 250K</span></div><p className="muted">Discovery is an initial liquidity and size screen. It does not make buy recommendations. Atlas will still apply momentum, relative-strength, volatility and risk filters after you add candidates.</p>{universeInfo&&<div className="universeMeta">{universeInfo.total_qualified} candidates found · {universeCandidates.length} new to your universe · Source: {universeInfo.source} · {new Date(universeInfo.as_of).toLocaleString()}</div>}{universeCandidates.length>0&&<><div className="universeActions"><b>{universeSelected.length} selected</b><button className="secondaryButton small" onClick={()=>setUniverseSelected(universeCandidates.map(c=>c.ticker))}>Select all</button><button className="secondaryButton small" onClick={()=>setUniverseSelected([])}>Clear</button><button className="primaryButton" onClick={addDiscoveredToUniverse} disabled={universeAddBusy||universeSelected.length===0}>{universeAddBusy?<><RefreshCw size={15} className="spin"/>Adding…</>:<>Add {universeSelected.length?`${universeSelected.length} selected`:"selected"} to universe</>}</button></div><div className="discoveryList">{universeCandidates.map(c=><label className="discoveryRow" key={c.ticker}><input type="checkbox" checked={universeSelected.includes(c.ticker)} onChange={e=>setUniverseSelected(old=>e.target.checked?[...old,c.ticker]:old.filter(t=>t!==c.ticker))}/><span className="discoveryCompany"><b>{c.ticker} · {c.name}</b><small>{c.sector} · {c.exchange}</small></span><span><b>{c.price==null?"—":money(c.price)}</b><small>Price</small></span><span><b>{c.market_cap==null?"—":money(c.market_cap)}</b><small>Market cap</small></span><span><b>{c.volume==null?"—":Number(c.volume).toLocaleString()}</b><small>Volume</small></span></label>)}</div><p className="muted">{universeInfo?.source_note||"Showing up to 200 new candidates."} Newly added symbols are draft changes until you save the strategy.</p></>}</section>        {tab==="Watchlist"&&<section className="panel universeScoresPanel">
          <div className="sectionTitle universeScoreHeading"><div><div className="eyebrow">FULL UNIVERSE</div><h2>Universe scores & price potential</h2><p>All configured stocks, including those filtered out of recommendations.</p></div><button className="secondaryButton" onClick={()=>loadUniverseScores(true)} disabled={universeScoresBusy}><RefreshCw size={15} className={universeScoresBusy?"spin":""}/>{universeScoresBusy?"Refreshing…":"Refresh universe"}</button></div>
          <div className="universeScoreControls">
            <label>Filter<select value={universeFilter} onChange={e=>setUniverseFilter(e.target.value)}><option>All</option><option>Qualified</option><option>Filtered</option><option>Missing data</option></select></label>
            <label>Sort<select value={universeSort} onChange={e=>setUniverseSort(e.target.value)}><option value="score">Score</option><option value="upside">Upside</option><option value="downside">Downside</option><option value="ticker">Ticker</option></select></label>
            <button className="secondaryButton" onClick={()=>loadUniverseScores(false)} disabled={universeScoresBusy}>{universeScoresBusy?"Loading…":"Load scores"}</button>
          </div>
          <div className="universeScoreList">{[...universeRows]
            .filter(row=>universeFilter==="All"||(universeFilter==="Missing data"?row.status==="Missing data":row.status===universeFilter))
            .sort((a,b)=>universeSort==="ticker"?a.ticker.localeCompare(b.ticker):universeSort==="upside"?(b.upside_pct??-999)-(a.upside_pct??-999):universeSort==="downside"?(a.downside_pct??999)-(b.downside_pct??999):(b.score??-1)-(a.score??-1))
            .map(row=><div className="universeScoreRow" key={row.ticker}>
              <div className="universeTicker"><b>{row.ticker}</b><small>{row.name}</small></div>
              <div className="universeMetric"><small>SCORE</small><ScoreTooltip score={row.score??0} ticker={row.ticker} factors={row.factors} summary={row.selection_summary} reasons={row.why_selected}/></div>
              <div className="universeMetric"><small>PRICE</small><b>{row.price==null?"—":money(row.price)}</b></div>
              <div className="universeMetric positive"><small>UPSIDE</small><b>{row.upside_pct==null?"—":pct(row.upside_pct)}</b></div>
              <div className="universeMetric negative"><small>DOWNSIDE</small><b>{row.downside_pct==null?"—":pct(row.downside_pct)}</b></div>
              <div className="universeStatus"><span className={row.status==="Qualified"?"qualified":row.status==="Filtered"?"filtered":"missing"}>{row.status}</span><small>{row.reason}</small></div>
              <button className="universeAddButton" onClick={()=>addUniverseStock(row)} disabled={selectedStocks.some(s=>s.ticker===row.ticker)}>{selectedStocks.some(s=>s.ticker===row.ticker)?"In My Strategy":"Add to My Strategy"}</button>
            </div>)}
            {!universeRows.length&&!universeScoresBusy&&<div className="empty">Select Load scores to evaluate your configured universe.</div>}
          </div>
          <p className="muted">Upside/downside are measured from current price to Atlas's calculated target/stop. Adding a filtered stock is a manual choice, not a recommendation.</p>
        </section>}
<section className="panel settings"><div className="sectionTitle"><div><div className="eyebrow">CURRENT UNIVERSE</div><h2>{strategy.universe.length} tracked symbols</h2><p>These tickers are evaluated by Atlas's quantitative engine.</p></div><button className="secondaryButton" onClick={()=>setTab("Strategy Settings")}>Edit strategy</button></div><div className="tickerCloud">{strategy.universe.map(t=><span key={t}>{t}</span>)}</div></section></>}
        <footer><span>ATLAS <b>v0.5.0</b></span><span>Market data: Yahoo Finance via yfinance · daily, unofficial feed</span><span>Informational research only · no automated trading</span></footer>
      </div>
    </main>
  </div>;
}
function Field({label,children}:{label:string;children:any}){return <label className="field"><span>{label}</span>{children}</label>}
function Metric({label,value}:{label:string;value:string|number}){return <div className="miniMetric"><small>{label}</small><b>{value}</b></div>}
function ScoreTooltip({score,ticker,factors,summary,reasons}:{score:number;ticker:string;factors?:Record<string,number>;summary?:string;reasons?:string[]}){
  const [open,setOpen]=useState(false);
  const factorLabels:Record<string,string>={momentum:"Momentum",relative_strength:"Relative strength",quality:"Quality",valuation:"Valuation",risk:"Risk",liquidity:"Liquidity"};
  const entries=Object.entries(factors||{}).filter(([key,value])=>factorLabels[key]&&Number.isFinite(Number(value))).sort((a,b)=>Number(b[1])-Number(a[1]));
  const strongest=entries.filter(([,value])=>Number(value)>=60).slice(0,2);
  const weakest=entries.filter(([,value])=>Number(value)<45).slice(-2).reverse();
  const describe=(value:number)=>value>=70?"strong":value>=60?"positive":value>=50?"middle-range":value>=40?"soft":"weak";
  const plainEnglish=entries.length
    ? `${strongest.length?`The strongest signals are ${strongest.map(([key,value])=>`${factorLabels[key]} (${describe(Number(value))}, ${Number(value).toFixed(0)}/100)`).join(" and ")}.`:"No factor stands out as a strong positive."} ${weakest.length?`The main areas holding the score back are ${weakest.map(([key,value])=>`${factorLabels[key]} (${describe(Number(value))}, ${Number(value).toFixed(0)}/100)`).join(" and ")}.`:"There are no especially weak factor readings."} Atlas combines these factor readings using the active strategy weights to produce the overall score.`
    : "Factor-level data is not available for this row, so Atlas cannot explain which individual signals drove the score. The displayed score is the overall screening result.";
  return <span className="scoreTooltipWrap">
    <button type="button" className="scoreTooltipTrigger" aria-label={`Explain ${ticker} score`} aria-expanded={open} onClick={()=>setOpen(v=>!v)}>
      <span>{Number(score||0).toFixed(0)}</span><small> SCORE <span className="scoreInfoMark">ⓘ</span></small>
    </button>
    {open&&<div className="scoreTooltipPanel" role="dialog" aria-label={`${ticker} score explanation`}>
      <div className="scoreTooltipHead"><b>{ticker} · Why this score?</b><button type="button" aria-label="Close score explanation" onClick={()=>setOpen(false)}>×</button></div>
      <div className="scoreTooltipValue">{Number(score||0).toFixed(0)}<small> / 100</small></div>
      <div className="scoreTooltipSubhead">Scoring summary</div>
      <p>{summary||`${ticker} earned an overall score of ${Number(score||0).toFixed(1)} out of 100 from Atlas's weighted quantitative screening factors.`}</p>
      <div className="scoreTooltipSubhead">Plain-English explanation</div>
      <p>{plainEnglish}</p>
      {entries.length>0&&<><div className="scoreTooltipSubhead">Factor scores</div><div className="scoreFactorList">{entries.map(([key,value])=><div key={key}><span>{factorLabels[key]}</span><b>{Number(value).toFixed(0)} / 100</b></div>)}</div></>}
      {!!reasons?.length&&<><div className="scoreTooltipSubhead">Selection notes</div><ul>{reasons.slice(0,5).map((reason,i)=><li key={i}>{reason}</li>)}</ul></>}
      <small className="scoreTooltipFoot">This is a relative screening score, not a probability of return or a guarantee of performance. Factor readings are combined using the active strategy weights.</small>
    </div>}
  </span>;
}
function Recommendations({dashboard,loading,onRefresh,selected,onAdd,refreshStatus}:{dashboard:Dashboard|null;loading:boolean;onRefresh:()=>void;selected:any[];onAdd:(c:Candidate)=>void;refreshStatus:any}){
  const list=[...(dashboard?.primary||[]),...(dashboard?.alternates||[]),...(dashboard?.speculative||[])];
  const chosen=new Set(selected.map(x=>x.ticker));
  const filterNote=dashboard?.warnings?.find(w=>w.startsWith("Candidate filtering:"));
  const fundamentalsNote=dashboard?.warnings?.find(w=>w.startsWith("Quality and valuation scores"));
  const otherWarnings=dashboard?.warnings?.filter(w=>w!==filterNote&&w!==fundamentalsNote&&!w.startsWith("Market-data exclusions:"))||[];
  return <>
    {filterNote&&<section className="filterSummary"><div className="filterSummaryTitle"><span className="filterIcon"><Activity size={16}/></span><div><b>Candidate filtering</b><small>{dashboard?.summary.screened??0} stocks screened · {dashboard?.summary.qualified??0} qualified</small></div></div><p>{filterNote.replace(/^Candidate filtering: /,"")}</p></section>}
    {!!dashboard?.data_exclusions?.length&&<section className="dataExclusionPanel"><div className="dataExclusionHeading"><span><Database size={16}/></span><div><b>Excluded due to missing market data</b><small>{dashboard.data_exclusions.length} ticker(s) were not scored. These are data gaps, not failed investment filters.</small></div></div><div className="dataExclusionList">{dashboard.data_exclusions.slice(0,30).map(item=><div className="dataExclusionRow" key={item.ticker}><b>{item.ticker}</b><span className="dataStatusTag">{item.queue_status==="pending"||item.queue_status==="in_progress"?"Refresh queued":item.queue_status==="failed"?"Download failed":item.status==="stale_data"?"Stale history":item.status==="benchmark_unavailable"?"Benchmark unavailable":"No history"}</span><small>{item.reason}</small></div>)}</div>{dashboard.data_exclusions.length>30&&<p className="muted">Showing first 30 of {dashboard.data_exclusions.length} affected tickers.</p>}</section>}
    <section className="panel"><div className="sectionTitle"><div><div className="eyebrow">DISCOVERY</div><h2>Ranked opportunities</h2><p>Atlas evaluates your universe and ranks candidates. Nothing enters My Strategy until you add it.</p></div><button className="secondaryButton" onClick={onRefresh} disabled={loading}><RefreshCw size={15} className={loading?"spin":""}/> {loading?"Refreshing prices…":"Refresh Prices"}</button></div>
    {loading&&!list.length?<div className="empty">Updating market data and building recommendations…</div>:!list.length?<div className="empty"><h2>No recommendations available yet</h2><p>Atlas will display candidates here as market data becomes available. Check the data status above.</p></div>:<div className="candidateList">{list.map((c,i)=><div key={c.ticker} className="candidateWrap"><CandidateRow c={c} rank={i+1}/><div className="recommendAction"><span>{money(c.allocation||c.position_cost||0)} suggested allocation · {c.recommended_shares??c.shares??0} shares</span><button className="primaryButton small" disabled={chosen.has(c.ticker)} onClick={()=>onAdd(c)}>{chosen.has(c.ticker)?"Added to strategy":"Add to My Strategy"}</button></div></div>)}</div>}
    </section>
    {fundamentalsNote&&<div className="dataInfo"><span><Database size={15}/></span><p>{fundamentalsNote}</p></div>}
    {otherWarnings.length>0&&<div className="warningBox">{otherWarnings.map((w,i)=><p key={i}><CircleAlert size={14}/>{w}</p>)}</div>}
    <div className="dataFoot">Last price refresh attempt: {refreshStatus?.last_refresh_attempt_at?localDateTime(refreshStatus.last_refresh_attempt_at):"Not recorded"} ({refreshStatus?.prices_refresh_status||"unknown"}) · Latest daily bar: {refreshStatus?.latest_daily_price_date||"Not recorded"} · Recommendation snapshot: {dashboard?.as_of?localDateTime(dashboard.as_of):"waiting"} · Yahoo Finance via yfinance.</div></>;
}
function MyStrategy({stocks,latestRecommendations,onUpdateRecommendation,onRemove,onPurchase,onSale,onUndoPurchase,onRefreshPrices,refreshingPrices,pricesUpdatedAt}:{stocks:any[];latestRecommendations:any[];onUpdateRecommendation:(ticker:string,recommendation:any)=>Promise<void>;onRemove:(ticker:string)=>void;onPurchase:(ticker:string,shares:number,price:number)=>Promise<void>;onSale:(ticker:string,shares:number,price:number)=>Promise<void>;onUndoPurchase:(ticker:string,tradeId:number,shares:number,price:number)=>Promise<void>;onRefreshPrices:()=>void;refreshingPrices:boolean;pricesUpdatedAt:string|null}){
  const [forms,setForms]=useState<Record<string,{shares:string;price:string;open:boolean;busy:boolean;saleOpen?:boolean}>>({});
  const update=(ticker:string,patch:any)=>setForms(old=>({...old,[ticker]:{shares:"1",price:"",open:false,busy:false,...old[ticker],...patch}}));
  const submit=async(x:any)=>{const f=forms[x.ticker]||{shares:"1",price:String(x.current_price||""),open:true,busy:false};const q=Number(f.shares),p=Number(f.price);if(!(q>0&&p>0))return;update(x.ticker,{busy:true});try{await onPurchase(x.ticker,q,p);update(x.ticker,{open:false,busy:false});}catch(e:any){alert(e.message||"Purchase could not be recorded.");update(x.ticker,{busy:false});}};
  const submitSale=async(x:any)=>{const f=forms[x.ticker]||{shares:"1",price:String(x.current_price||""),open:false,busy:false};const q=Number(f.shares),p=Number(f.price);if(!(q>0&&q<=Number(x.shares_owned)&&p>0))return;update(x.ticker,{busy:true});try{await onSale(x.ticker,q,p);update(x.ticker,{saleOpen:false,busy:false});}catch(e:any){alert(e.message||"Sale could not be recorded.");update(x.ticker,{busy:false});}};
  const livePositions=stocks.filter((x:any)=>Number(x.shares_owned)>0);
  const liveCost=livePositions.reduce((sum:number,x:any)=>sum+Number(x.cost_basis||0),0);
  const liveValue=livePositions.reduce((sum:number,x:any)=>sum+Number(x.market_value||0),0);
  const livePnl=liveValue-liveCost;
  const liveReturn=liveCost>0?livePnl/liveCost*100:0;
  const quoteRefreshTimes=stocks.map((x:any)=>x.price_fetched_at).filter(Boolean).sort((a:string,b:string)=>new Date(b).getTime()-new Date(a).getTime());
  const latestQuoteRefresh=quoteRefreshTimes[0]||null;
  const dailyDates=stocks.map((x:any)=>x.price_as_of).filter(Boolean).sort();
  const latestDailyDate=dailyDates.length?dailyDates[dailyDates.length-1]:null;
  return <section className="panel myStrategy"><div className="sectionTitle myStrategyHeader"><div className="myStrategyHeaderCopy"><div className="eyebrow">APPROVED STOCKS & LIVE POSITIONS</div><h2>My Strategy</h2><p>Track current quant scores and recommended position sizes alongside your consolidated unrealized return and purchase-lot-specific entry, stop, target, and sell signals.</p></div><div className="strategyRefreshControl"><button className="secondaryButton" onClick={onRefreshPrices} disabled={refreshingPrices||!stocks.length}><RefreshCw size={15} className={refreshingPrices?"spin":""}/>{refreshingPrices?"Refreshing prices…":"Refresh Prices"}</button><small className="strategyPriceRefreshTime">{latestQuoteRefresh?`Latest quote data fetched ${localDateTime(latestQuoteRefresh)}`:latestDailyDate?`Latest available daily price date ${localDateTime(latestDailyDate)} (not the refresh time)`:"Price refresh time unavailable until market data is received."}</small></div></div>
  <section className="livePerformancePanel">
    <div className="livePerformanceHeading"><div><div className="eyebrow">PORTFOLIO PERFORMANCE</div><h3>Live position performance</h3><p>Based on recorded purchases and the latest available prices for positions you currently own.</p></div><span className="livePositionCount">{livePositions.length} live {livePositions.length===1?"position":"positions"}</span></div>
    <div className="livePerformanceMetrics">
      <div className="livePerformanceMetric"><small>MARKET VALUE</small><b>{money(liveValue)}</b></div>
      <div className="livePerformanceMetric"><small>INVESTED COST</small><b>{money(liveCost)}</b></div>
      <div className={`livePerformanceMetric ${livePnl>=0?"positive":"negative"}`}><small>UNREALIZED P/L</small><b>{livePnl>=0?"+":""}{money(livePnl)}</b></div>
      <div className={`livePerformanceMetric ${livePnl>=0?"positive":"negative"}`}><small>RETURN</small><b>{liveCost>0?`${liveReturn>=0?"+":""}${liveReturn.toFixed(2)}%`:"—"}</b></div>
    </div>
    {livePositions.length>0?<div className="livePerformanceHoldings">{livePositions.map((x:any)=>{const pnl=Number(x.unrealized_pnl||0),ret=Number(x.unrealized_pnl_pct||0);return <div className="livePerformanceHolding" key={x.ticker}><div className="liveHoldingIdentity"><b>{x.ticker}</b><small>{Number(x.shares_owned).toLocaleString()} shares</small></div><div className="liveHoldingValue"><b>{money(Number(x.market_value||0))}</b><small>Cost {money(Number(x.cost_basis||0))}</small></div><div className={`liveHoldingPnl ${pnl>=0?"positive":"negative"}`}><b>{pnl>=0?"+":""}{money(pnl)}</b><small>{ret>=0?"+":""}{ret.toFixed(2)}%</small></div></div>})}</div>:<p className="livePerformanceEmpty">Record a purchase to start tracking live position performance. Stocks added without purchases remain watchlist positions and are not included in these totals.</p>}
    <p className="livePerformanceFoot">Unrealized performance excludes fees, taxes, and dividends. Values use the latest quote available to Atlas and may be delayed.</p>
  </section>
  <section className="strategyAdvicePanel">
    <div className="livePerformanceHeading"><div><div className="eyebrow">STRATEGY ACTIONS</div><h3>Buy / sell recommendations</h3><p>Share quantities use the latest Recommendations-tab allocation and your recorded holdings. Review each trade before placing it.</p></div></div>
    <div className="strategyAdviceList">
      {stocks.map((x:any)=>{
        // Buy/sell sizing must follow the latest ranked Recommendations-tab allocation,
        // not the historical sizing snapshot saved when this ticker was first added.
        const saved=x.recommendation||{};
        const latest=latestRecommendations.find((r:any)=>r.ticker===x.ticker);
        const c=latest||saved;
        const current=Number(x.current_price||0), entry=Number(c.entry||0), stop=Number(c.stop||0), target=Number(c.target||0);
        const owned=Math.max(0,Math.floor(Number(x.shares_owned||0)));
        const recommended=Math.max(0,Math.floor(Number(c.recommended_shares??c.shares??0)));
        const shortfall=Math.max(0,recommended-owned), excess=Math.max(0,owned-recommended);
        let label="HOLD", tone="neutral", quantity=0, direction="", detail="Your recorded position is aligned with the saved portfolio size.";
        if(!(current>0&&entry>0&&stop>0&&target>0)){label="WAIT";detail="Refresh prices or update saved recommendation levels before acting.";}
        else if(current<=stop){label="SELL / EXIT";tone="danger";quantity=owned;direction="SELL";detail=owned>0?"Stop level reached. Review exiting the shares currently held.":"Stop level reached, but no shares are recorded.";}
        else if(current>=target){label="SELL / TAKE PROFIT";tone="success";quantity=owned;direction="SELL";detail=owned>0?"Target reached. Review taking profit on the shares currently held.":"Target reached, but no shares are recorded.";}
        else if(excess>0){label="SELL / TRIM";tone="success";quantity=excess;direction="SELL";detail=`Your recorded position is ${excess} share(s) above the saved portfolio target. Review trimming only the excess.`;}
        else if(current<=entry&&shortfall>0){label="BUY";tone="buy";quantity=shortfall;direction="BUY";detail=`Below the saved entry. Add ${shortfall} share(s) to move toward the saved portfolio target.`;}
        else if(current>=target*0.97){label="HOLD · NEAR TARGET";tone="watch";detail="Within 3% of the saved target; avoid adding while price is near target.";}
        else if(shortfall>0){label="HOLD";detail=`Portfolio is ${shortfall} share(s) below target, but price is above the saved entry. Wait for a better entry.`;}
        const actionValue=quantity*current;
        return <div className="strategyAdviceRow" key={x.ticker}>
          <div className="strategyAdviceIdentity"><b>{x.ticker}</b><small>{owned} owned · {recommended} target</small></div>
          <div className="strategyAdviceAction"><span className={`strategyActionPill ${tone}`}>{label}</span><small>{detail}</small></div>
          {quantity>0?<div className="strategyAdviceQuantity"><b>{direction} {quantity} shares</b><small>{money(actionValue)} incremental value</small></div>:null}
        </div>;
      })}
      {!stocks.length&&<p className="livePerformanceEmpty">Add a recommended stock to see its suggested share count and current action.</p>}
    </div>
    <p className="livePerformanceFoot">These are rule-based prompts, not orders. Atlas does not place trades. Sell quantities are limited to shares recorded in My Strategy; confirm tax and portfolio considerations before acting.</p>
  </section>
  {!stocks.length?<div className="empty"><Bookmark size={26}/><h2>No stocks selected</h2><p>Your strategy is empty. Review recommendations and add the stocks you want to follow.</p></div>:stocks.map((x)=>{const latestForCard=latestRecommendations.find((r:any)=>r.ticker===x.ticker);const c=latestForCard||x.recommendation||{},latestSizing=c,current=Number(x.current_price||0),stop=Number(c.stop||0),entry=Number(c.entry||0),target=Number(c.target||0),score=Number(c.score||0),lo=Math.min(...[current,stop,entry,target].filter(v=>v>0)),hi=Math.max(...[current,stop,entry,target].filter(v=>v>0)),span=Math.max(hi-lo,0.01),pos=(v:number)=>Math.max(0,Math.min(100,(v-lo)/span*100));const f=forms[x.ticker]||{shares:"1",price:String(current||""),open:false,busy:false};let action="LEVELS UNAVAILABLE",actionTone="neutral",actionDetail="Refresh market data and confirm stop, entry, and target levels.";if(current>0&&stop>0&&entry>0&&target>0){if(current<=stop){action="STOP REACHED · REVIEW EXIT";actionTone="danger";actionDetail="Price is at or below the planned stop-loss.";}else if(current>=target){action="TARGET REACHED · REVIEW PROFIT";actionTone="success";actionDetail="Price is at or above the target price.";}else if(current<=entry){action="BUY ZONE";actionTone="buy";actionDetail="Price is at or below the suggested entry and above the stop-loss.";}else if(current>=target*0.97){action="HOLD · NEAR TARGET";actionTone="watch";actionDetail="Price is within 3% of the target.";}else{action="HOLD";actionTone="neutral";actionDetail="Price is between the suggested entry and target.";}}return <div className={`strategyPosition ${Number(x.shares_owned)>0?"hasLivePosition":"watchPosition"}`} key={x.ticker}>
    <div className="strategyPositionHead"><div><b>{x.ticker}</b><small>{x.price_source==="15m"?"15-min quote · ":"Daily close · "}{x.price_as_of?localDateTime(x.price_as_of):"Quote date unavailable"}</small></div><div className="strategyHeadMetrics"><div className="strategyScorePill"><small>QUANT SCORE</small><ScoreTooltip score={score} ticker={x.ticker} factors={c.factors} summary={c.selection_summary} reasons={c.why_selected}/></div><div className="strategyCurrent"><small>CURRENT PRICE</small><b>{money(current)}</b></div></div></div>
    <div className="strategyPositionPlanRow"><div className="strategyActionRow"><span className={`strategyActionPill ${actionTone}`}>{action}</span></div>
    <div className="savedSharePlan"><span>RECOMMENDED POSITION</span><b>{Math.max(0,Math.floor(Number(latestSizing.recommended_shares??latestSizing.shares??0)))} shares</b><small>{money(Number(latestSizing.position_cost??latestSizing.allocation??0))} latest recommended allocation</small></div></div>
    <div className="levelLegend"><span className="stopLegend">STOP LOSS <b>{money(stop)}</b></span><span className="entryLegend">SUGGESTED ENTRY <b>{money(entry)}</b></span><span className="currentLegend">CURRENT PRICE <b>{money(current)}</b></span><span className="targetLegend">TARGET <b>{money(target)}</b></span></div>
    <div className="levelTrack"><i className="levelBase"/><i className="levelStop" style={{left:`${pos(stop)}%`}}/><i className="levelEntry" style={{left:`${pos(entry)}%`}}/><i className="levelCurrent" style={{left:`${pos(current)}%`}}/><i className="levelTarget" style={{left:`${pos(target)}%`}}/><span className="levelDot stopDot" style={{left:`${pos(stop)}%`}}/><span className="levelDot entryDot" style={{left:`${pos(entry)}%`}}/><span className="levelDot currentDot" style={{left:`${pos(current)}%`}}/><span className="levelDot targetDot" style={{left:`${pos(target)}%`}}/></div>
    {Number(x.shares_owned)>0?<div className="positionPerformance"><div><small>SHARES OWNED</small><b>{Number(x.shares_owned).toLocaleString()}</b></div><div><small>UNREALIZED P/L · TOTAL RETURN</small><b className={Number(x.unrealized_pnl)>=0?"green":"red"}>{money(Number(x.unrealized_pnl))} ({pct(Number(x.unrealized_pnl_pct||0))})</b></div></div>:<p className="muted">No purchase recorded yet.</p>}
    {!!(x.trades||[]).some((t:any)=>t.action==="purchase")&&<div className="purchaseLots"><div className="purchaseLotsTitle">PURCHASE LOTS · RISK & RETURN</div>{(x.trades||[]).filter((t:any)=>t.action==="purchase").map((t:any)=>{const lotShares=Number(t.shares||0),lotPrice=Number(t.price||0),lotCost=Number(t.total||lotShares*lotPrice),lotStop=Number(t.stop??c.stop??0),lotTarget=Number(t.target??c.target??0),lotEntry=Number(t.entry??lotPrice),lotPnl=(current-lotPrice)*lotShares,lotReturn=lotPrice>0?(current-lotPrice)/lotPrice*100:0;let lotAction="HOLD",lotTone="neutral";if(current>0&&lotStop>0&&current<=lotStop){lotAction="SELL · STOP REACHED";lotTone="danger";}else if(current>0&&lotTarget>0&&current>=lotTarget){lotAction="SELL · TARGET REACHED";lotTone="success";}const vals=[lotStop,lotTarget,current].filter(v=>v>0),lmin=Math.min(...vals),lmax=Math.max(...vals),lspan=Math.max(lmax-lmin,.01),lp=(v:number)=>Math.max(0,Math.min(100,(v-lmin)/lspan*100));return <div className="purchaseLot" key={t.id}><div className="purchaseLotInfo"><b>{localDateTime(t.created_at)} · {lotShares.toLocaleString()} shares</b><small>Purchased {money(lotPrice)} per share · {money(lotCost)} total cost</small><span className={`purchaseLotReturn ${lotPnl>=0?"green":"red"}`}>{lotPnl>=0?"+":""}{money(lotPnl)} · {lotReturn>=0?"+":""}{lotReturn.toFixed(2)}% unrealized</span><span className={`strategyActionPill ${lotTone}`}>{lotAction}</span><div className="levelLegend"><span className="stopLegend">STOP <b>{money(lotStop)}</b></span><span className="purchaseLegend">PURCHASE <b>{money(lotPrice)}</b></span><span className="currentLegend">CURRENT <b>{money(current)}</b></span><span className="targetLegend">TARGET <b>{money(lotTarget)}</b></span></div><div className="levelTrack"><i className="levelBase"/><i className="levelStop" style={{left:`${lp(lotStop)}%`}}/><i className="levelPurchase" style={{left:`${lp(lotPrice)}%`}}/><i className="levelCurrent" style={{left:`${lp(current)}%`}}/><i className="levelTarget" style={{left:`${lp(lotTarget)}%`}}/><span className="levelDot stopDot" style={{left:`${lp(lotStop)}%`}}/><span className="levelDot purchaseDot" style={{left:`${lp(lotPrice)}%`}}/><span className="levelDot currentDot" style={{left:`${lp(current)}%`}}/><span className="levelDot targetDot" style={{left:`${lp(lotTarget)}%`}}/></div></div><div className="purchaseLotActions"><button className="secondaryButton small" disabled={Number(x.shares_owned)<=0} onClick={()=>update(x.ticker,{saleOpen:true,shares:String(Math.min(lotShares,Number(x.shares_owned))),price:String(current||"")})}>Sell</button><button className="secondaryButton small dangerButton" onClick={()=>onUndoPurchase(x.ticker,t.id,lotShares,lotPrice).catch((e:any)=>alert(e.message||"Could not remove purchase."))}>Remove</button></div></div>})}</div>}
    {f.saleOpen&&<div className="purchaseForm saleForm"><label>Shares to sell<input type="number" min="1" max={Number(x.shares_owned)} step="1" value={f.shares} onChange={e=>update(x.ticker,{shares:e.target.value})}/></label><label>Sale price per share ($)<input type="number" min="0.01" step="0.01" value={f.price} onChange={e=>update(x.ticker,{price:e.target.value})}/></label><b className="purchaseTotal">Proceeds {money(Number(f.shares||0)*Number(f.price||0))}</b><button className="primaryButton small" disabled={f.busy||!(Number(f.shares)>0&&Number(f.shares)<=Number(x.shares_owned)&&Number(f.price)>0)} onClick={()=>submitSale(x)}>{f.busy?"Recording…":"Confirm sale"}</button><button className="secondaryButton small" onClick={()=>update(x.ticker,{saleOpen:false})}>Cancel</button></div>}
    {f.open?<div className="purchaseForm"><label>Shares purchased<input type="number" min="1" step="1" value={f.shares} onChange={e=>update(x.ticker,{shares:e.target.value})}/></label><label>Purchase price per share ($)<input type="number" min="0.01" step="0.01" value={f.price} onChange={e=>update(x.ticker,{price:e.target.value})}/></label><b className="purchaseTotal">Total {money(Number(f.shares||0)*Number(f.price||0))}</b><button className="primaryButton small" disabled={f.busy||!(Number(f.shares)>0&&Number(f.price)>0)} onClick={()=>submit(x)}>{f.busy?"Recording…":"Confirm purchase"}</button><button className="secondaryButton small" onClick={()=>update(x.ticker,{open:false})}>Cancel</button></div>:<button className="primaryButton small" onClick={()=>update(x.ticker,{open:true,price:String(current||"")})}>＋ Record purchase</button>}
    <div className="strategyPositionFoot"><small>Added {localDateTime(x.added_at)}</small><button className="secondaryButton small" onClick={()=>onRemove(x.ticker)}>Remove from strategy</button></div>
  </div>})}</section>;
}

function Overview({dashboard,loading,onScreen}:{dashboard:Dashboard|null;loading:boolean;onScreen:()=>void}){
  if(!dashboard)return <div className="empty panel"><BarChart3 size={28}/><h2>No screening results yet</h2><p>Run the stock screen to retrieve quotes, score your universe, and calculate risk-sized opportunities.</p><button className="primaryButton" onClick={onScreen} disabled={loading}>Run stock screen</button></div>;
  const chart=dashboard.primary.map((x,i)=>({name:x.ticker,score:x.score}));
  return <>
    <div className="metricsGrid">
      <Metric label="SYMBOLS SCREENED" value={dashboard.summary.screened}/>
      <Metric label="QUALIFIED SETUPS" value={dashboard.summary.qualified}/>
      <Metric label="MODEL CAPITAL ALLOCATED" value={money(dashboard.summary.allocated)}/>
      <Metric label="CASH RESERVE" value={money(dashboard.summary.reserve)}/>
    </div>
    {dashboard.market_regime&&<section className="panel regimePanel"><div className="sectionTitle"><div><div className="eyebrow">MARKET CONDITIONS</div><h2>{dashboard.market_regime.label}</h2><p>{dashboard.market_regime.reason}</p></div><span className="regimeTag">{dashboard.market_regime.regime.replace("_"," ")}</span></div><div className="riskLine"><span>Active scoring weights</span><b>{dashboard.effective_weights?`Momentum ${dashboard.effective_weights.momentum}% · Relative ${dashboard.effective_weights.relative_strength}% · Risk ${dashboard.effective_weights.risk}% · Liquidity ${dashboard.effective_weights.liquidity}%`:"Run a screen to calculate"}</b></div>{dashboard.market_regime.volatility_20d!==undefined&&dashboard.market_regime.volatility_20d!==null&&<div className="riskLine"><span>SPY 20-day annualized volatility</span><b>{dashboard.market_regime.volatility_20d}%</b></div>}</section>}
    <div className="overviewGrid">
      <section className="panel"><div className="sectionTitle"><div><div className="eyebrow">TOP RANKED</div><h2>Recommended opportunities</h2><p>All qualified recommendations, ranked by transparent quantitative score.</p></div><TrendingUp size={18}/></div>
        <div className="candidateList">{dashboard.primary.map((c,i)=><CandidateRow key={c.ticker} c={c} rank={i+1}/>)}</div>
      </section>
      <section className="panel"><div className="sectionTitle"><div><div className="eyebrow">PORTFOLIO RISK</div><h2>Model allocation</h2></div><ShieldCheck size={18}/></div>
        <div className="bigNumber">{money(dashboard.summary.allocated)}<small>allocated across whole-share positions</small></div>
        <div className="riskBar"><i style={{width:`${Math.min(100,dashboard.summary.planned_loss/(dashboard.strategy.capital*dashboard.strategy.max_loss_pct/100)*100)}%`}}/></div>
        <div className="riskLine"><span>Planned stop-loss exposure</span><b>{money(dashboard.summary.planned_loss)}</b></div>
        <div className="riskLine"><span>Configured loss budget</span><b>{money(dashboard.strategy.capital*dashboard.strategy.max_loss_pct/100)}</b></div>
        <div className="riskLine"><span>Modeled target profit</span><b className="green">{money(dashboard.summary.target_profit)}</b></div>
        <div className="riskLine"><span>Strategy horizon</span><b>{dashboard.strategy.horizon_days} trading days</b></div>
        <div className="riskNote"><ShieldCheck size={16}/>Position sizing is constrained by the configured risk budget. Gaps can cause realized losses to exceed stops.</div>
      </section>
    </div>
    {dashboard.speculative.length>0&&<section className="panel tablePanel"><div className="sectionTitle"><div><div className="eyebrow">HIGHER RISK</div><h2>Speculative watch</h2><p>Shown separately; not included in core allocation.</p></div></div><div className="candidateList">{dashboard.speculative.map((c,i)=><CandidateRow key={c.ticker} c={c} rank={i+1}/>)}</div></section>}
    {dashboard.warnings.length>0&&<div className="warningBox">{dashboard.warnings.map((w,i)=><p key={i}><CircleAlert size={14}/>{w}</p>)}</div>}
    <div className="dataFoot">Data as of {new Date(dashboard.as_of).toLocaleString()} · {dashboard.data_status} · Quote source may be delayed or unavailable.</div>
  </>;
}
function CandidateRow({c,rank}:{c:Candidate;rank:number}){
  const [expanded,setExpanded]=useState(false);
  const shares=c.recommended_shares??c.shares??0;
  // A BUY is shown only when the latest price is at/below the suggested entry
  // and remains above the stop. Otherwise the candidate is a HOLD/watch signal.
  const signal=Number(c.price)>0&&Number(c.entry)>0&&Number(c.stop)>0&&Number(c.price)<=Number(c.entry)&&Number(c.price)>Number(c.stop)?"BUY":"HOLD";
  return <div className="candidateWrap"><div className="candidate"><div className="rank">{rank}</div><div className="candidateName"><b>{c.ticker}</b><small>{c.name}</small></div><div className="scoreBox"><ScoreTooltip score={c.score} ticker={c.ticker} factors={c.factors} summary={c.selection_summary} reasons={c.why_selected}/><span className={`recommendSignal ${signal.toLowerCase()}`}>{signal}</span></div><div className="priceAndOutcomes"><div className="pricePill"><span>CURRENT PRICE</span><b>{money(c.price)}</b>{c.data_source!=="15m"&&<small>Daily close</small>}</div><div className="priceOutcomes"><div className="priceOutcome upside"><span>UPSIDE TO TARGET</span><b>{c.price>0?`${((c.target-c.price)/c.price*100)>=0?"+":""}${((c.target-c.price)/c.price*100).toFixed(1)}%`:"—"}</b></div><div className="priceOutcome downside"><span>DOWNSIDE TO STOP</span><b>{c.price>0?`${((c.stop-c.price)/c.price*100)>=0?"+":""}${((c.stop-c.price)/c.price*100).toFixed(1)}%`:"—"}</b></div></div></div><div className="levels"><span>Entry <b>{money(c.entry)}</b></span><span>Stop <b className="red">{money(c.stop)}</b></span><span>Target <b className="green">{money(c.target)}</b></span></div><div className="candidateStats"><b>{c.reward_risk.toFixed(2)}R</b><small>Reward / risk</small></div><div className="candidateStats"><b>{shares}</b><small>Shares</small></div><div className="candidateStats"><b>{money(c.planned_loss)}</b><small>Planned risk</small></div></div>
    <button className="researchToggle" onClick={()=>setExpanded(v=>!v)}>{expanded?"Hide research details":"Why selected · buying checklist · position size"}<ChevronDown size={14}/></button>
    {expanded&&<div className="researchDetails"><div className="companyProfile"><span>{c.sector||"Company"}</span><p>{c.company_description||"Company profile is not yet available in Atlas."}</p></div><p className="researchSummary">{c.selection_summary||`${c.ticker} ranked with a ${c.score.toFixed(1)} composite score.`}</p>
      <div className="researchColumns"><div><h4>Why it was selected</h4><ul>{(c.why_selected||[]).map((x,i)=><li key={i}>{x}</li>)}</ul></div><div><h4>What to check before buying</h4><ul>{(c.before_buy||[]).map((x,i)=><li key={i}>{x}</li>)}</ul></div></div>
      <div className="sharePlan"><div><span>Recommended whole shares</span><b>{shares}</b></div><div><span>Estimated position cost</span><b>{money(c.position_cost??c.allocation)}</b></div><div><span>Planned stop risk</span><b>{money(c.planned_loss)}</b></div><p>{c.share_rationale||(c.category==="Alternate"?"Recommended position sizing is constrained by the strategy risk budget and available cash.":"Position size is constrained by the strategy risk budget and available capital.")}</p></div>
      {(c.risk_notes||[]).map((x,i)=><p className="muted" key={i}>{x}</p>)}
    </div>}</div>;
}

export default App;
