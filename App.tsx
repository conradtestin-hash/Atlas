import { useEffect, useMemo, useState } from "react";
import {
  Activity, BarChart3, Bookmark, Check, ChevronDown, CircleAlert, LayoutDashboard,
  Database, FlaskConical, RefreshCw, Save, ShieldCheck, SlidersHorizontal, TrendingUp, Wallet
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
  company_description?: string; sector?: string;
  recommended_shares?: number; position_cost?: number; share_rationale?: string;
};
type LabMetrics = { periods:number; total_return_pct:number|null; annualized_return_pct:number|null; max_drawdown_pct:number|null; win_rate_pct:number|null; sharpe:number|null };
type StrategyLabResult = { method:string; static_profile:LabMetrics; adaptive_profile:LabMetrics; benchmark:LabMetrics; relative_winner:string; folds:any[]; warnings:string[]; as_of:string };
type LabHistory = { id:number; created_at:string; strategy_name:string; adaptive_return_pct:number|null; static_return_pct:number|null; benchmark_return_pct:number|null; adaptive_drawdown_pct:number|null; periods:number|null };
type OptimizationResult = { profile_name:string; weights:Record<string,number>; objective_score:number; metrics:any; valid_periods:number; profiles_tested:number; search_method:string; explanation:string[]; caveats:string[]; data_warnings:string[]; as_of:string };
type MarketDataStatus = { cached_symbols:number; cached_rows:number; queue_pending:number; queue_completed:number; queue_failed:number; current_ticker:string|null; cooldown_active:boolean; cooldown_until:string|null; worker_active:boolean; request_interval_seconds:number; last_failure:string|null };
type Dashboard = {
  data_status: string; as_of: string; strategy: Strategy;
  primary: Candidate[]; alternates: Candidate[]; speculative: Candidate[];
  summary: { screened: number; qualified: number; allocated: number; reserve: number; planned_loss: number; target_profit: number };
  market_regime?: { regime: string; label: string; reason: string; volatility_20d?: number|null; return_60d?: number|null };
  effective_weights?: Record<string, number>;
  warnings: string[];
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

function App() {
  const [tab,setTab] = useState("Overview");
  const [strategy,setStrategy] = useState<Strategy>(defaultStrategy);
  const [dashboard,setDashboard] = useState<Dashboard|null>(null);
  const [loading,setLoading] = useState(false);
  const [message,setMessage] = useState("Connect market data to run a current screen.");
  const [tickerText,setTickerText] = useState(defaultStrategy.universe.join(", "));
  const [saved,setSaved] = useState(false);
  const [versions,setVersions] = useState<any[]>([]);
  const [backtest,setBacktest] = useState<any>(null);
  const [strategyLab,setStrategyLab] = useState<StrategyLabResult|null>(null);
  const [optimization,setOptimization] = useState<OptimizationResult|null>(null);
  const [labHistory,setLabHistory] = useState<LabHistory[]>([]);
  const [error,setError] = useState("");
  const [marketDataStatus,setMarketDataStatus] = useState<MarketDataStatus|null>(null);
  const [cash,setCash] = useState<any>(null);
  const [cashAmount,setCashAmount] = useState("1000");
  const [cashNote,setCashNote] = useState("");
  const [cashAction,setCashAction] = useState("deposit");
  const [cashBusy,setCashBusy] = useState(false);
  const refreshCash = async()=>{try{const r=await fetch(`${API}/api/cash`);if(r.ok)setCash(await r.json());}catch{}};
  const submitCash = async()=>{setCashBusy(true);setError("");try{const r=await fetch(`${API}/api/cash/transaction`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:cashAction,amount:Number(cashAmount),note:cashNote})});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Cash update failed.");setCash(d);setCashNote("");setMessage("Cash ledger updated.");}catch(e:any){setError(e.message||"Cash update failed.");}finally{setCashBusy(false);}};
  const refreshMarketDataStatus = async () => { try { const r=await fetch(`${API}/api/market-data/status`); if(r.ok) setMarketDataStatus(await r.json()); } catch {} };

  const load = async () => {
    setLoading(true); setError("");
    try {
      const r = await fetch(`${API}/api/dashboard`);
      if (!r.ok) throw new Error(await r.text());
      const d = await r.json(); setStrategy(d.strategy); setTickerText(d.strategy.universe.join(", "));
      setDashboard(d); setMessage(d.data_status === "daily_unofficial" ? "Latest available daily quotes retrieved from Yahoo Finance via yfinance (unofficial; not an intraday feed)." : d.data_status === "cached_daily" ? "Screen results are using saved daily price history. Check the data warnings for stale symbols or unavailable prices." : d.data_status === "not_run" ? "Ready to screen. Market data is requested only when you select Run stock screen." : "No usable quotes available. Check market-data warnings and provider status.");
    } catch(e:any) { setError(e.message || "Unable to load Atlas."); }
    finally { setLoading(false); }
  };
  const screen = async () => {
    setLoading(true); setError("");
    try {
      const requestStrategy={...strategy,universe:tickerText.split(/[\s,;]+/).map(x=>x.trim().toUpperCase()).filter(Boolean)};
      setStrategy(requestStrategy);
      const r = await fetch(`${API}/api/screen`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy:requestStrategy})});
      const d = await r.json(); if(!r.ok) throw new Error(d.detail || "Screen failed.");
      setDashboard(d); setMessage(`Screen complete · ${d.summary.screened} symbols checked · ${d.summary.qualified} qualified.`); await refreshMarketDataStatus();
    } catch(e:any) { setError(e.message || "Screen failed."); }
    finally { setLoading(false); }
  };
  const saveStrategy = async () => {
    try {
      const payload={...strategy,universe:tickerText.split(/[\s,;]+/).map(x=>x.trim().toUpperCase()).filter(Boolean)};
      const r=await fetch(`${API}/api/strategies`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
      const d=await r.json(); if(!r.ok) throw new Error(d.detail||"Could not save.");
      setStrategy(d.strategy); setTickerText(d.strategy.universe.join(", ")); setSaved(true); setMessage(`Saved strategy version ${d.version}.`); await getVersions();
    } catch(e:any){setError(e.message||"Save failed.");}
  };
  const getVersions=async()=>{try{const r=await fetch(`${API}/api/strategies`);const d=await r.json();setVersions(d.versions||[]);}catch{}};
  const runBacktest=async()=>{setLoading(true);setError("");try{const r=await fetch(`${API}/api/backtest`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy})});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Backtest failed.");setBacktest(d);}catch(e:any){setError(e.message||"Backtest failed.");}finally{setLoading(false);}};
  const getLabHistory=async()=>{try{const r=await fetch(`${API}/api/strategy-lab/history`);const d=await r.json();setLabHistory(d.history||[]);}catch{}};
  const optimizeStrategy=async()=>{setLoading(true);setError("");try{const requestStrategy={...strategy,universe:tickerText.split(/[\s,;]+/).map(x=>x.trim().toUpperCase()).filter(Boolean)};const r=await fetch(`${API}/api/strategy/optimize`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy:requestStrategy})});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Strategy optimization failed.");setOptimization(d);}catch(e:any){setError(e.message||"Strategy optimization failed.");}finally{setLoading(false);}};
  const applyOptimization=()=>{if(!optimization)return;setStrategy(s=>({...s,weights:optimization.weights}));setSaved(false);setMessage("Optimized scoring profile applied. Save a new strategy version to keep it.");};
  const runStrategyLab=async()=>{setLoading(true);setError("");try{const requestStrategy={...strategy,universe:tickerText.split(/[\s,;]+/).map(x=>x.trim().toUpperCase()).filter(Boolean)};setStrategy(requestStrategy);const r=await fetch(`${API}/api/strategy-lab`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy:requestStrategy})});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Walk-forward validation failed.");setStrategyLab(d);await getLabHistory();}catch(e:any){setError(e.message||"Walk-forward validation failed.");}finally{setLoading(false);}};
  useEffect(()=>{load();getVersions();getLabHistory();refreshMarketDataStatus();refreshCash();const id=window.setInterval(()=>{refreshMarketDataStatus();refreshCash();},60000);return()=>window.clearInterval(id);},[]);
  const nav=[["Overview",LayoutDashboard],["Cash",Wallet],["Strategy Settings",SlidersHorizontal],["Backtesting",BarChart3],["Strategy Lab",FlaskConical],["Watchlist",Bookmark]] as const;
  const update=(key:keyof Strategy,value:any)=>{setStrategy(s=>({...s,[key]:value}));setSaved(false);};
  return <div className="shell">
    <aside className="sidebar">
      <div className="brand"><div className="brandIcon"><Activity/></div><div><b>ATLAS</b><small>QUANTITATIVE INVESTING</small></div></div>
      <div className="workspace"><span className="liveDot"/> PERSONAL WORKSPACE <ChevronDown size={13}/></div>
      <div className="navLabel">WORKSPACE</div>
      <nav>{nav.map(([name,Icon])=><button key={name} className={`navItem ${tab===name?"active":""}`} onClick={()=>setTab(name)}><Icon size={17}/>{name}</button>)}</nav>
      <div className="sideBottom"><div className="statusCard"><Database size={17}/><div><b>Rules engine</b><small>No AI or Ollama required</small></div><Check size={15}/></div><small className="muted">Atlas v0.2 · No trade execution</small></div>
    </aside>
    <main className="main">
      <header className="topbar"><div>Workspace <span>/</span> <b>{tab}</b></div><div className="topRight"><span className="statusPill"><i/> RULE-BASED ENGINE</span><button className="iconButton" onClick={load}><RefreshCw size={17}/></button></div></header>
      <div className="content">
        <div className="pageHead"><div><div className="eyebrow">QUANTITATIVE INVESTMENT WORKSPACE</div><h1>{tab==="Overview"?"Your market dashboard":tab}</h1><p>Transparent screening, measurable risk, and updateable strategy rules.</p></div><button className="primaryButton" onClick={screen} disabled={loading}><RefreshCw size={16}/>{loading?"Working…":"Run stock screen"}</button></div>
        <div className="notice"><span><i/> {message}</span><span>{strategy.horizon_days} trading-day return window</span></div>
        <div className="notice marketQueueNotice"><span><i/> Market data · {marketDataStatus?.cached_symbols ?? 0} symbols cached · {marketDataStatus?.queue_completed ?? 0} completed · {marketDataStatus?.queue_pending ?? 0} queued{marketDataStatus?.current_ticker ? ` · Fetching ${marketDataStatus.current_ticker}` : ""}</span><span>{marketDataStatus?.worker_active ? `Serial sync · one ticker every ${marketDataStatus.request_interval_seconds}s · no cooldown` : marketDataStatus?.queue_failed ? `${marketDataStatus.queue_failed} failed` : "Queue idle · no cooldown"}</span></div>
        {error&&<div className="error"><CircleAlert size={16}/>{error}</div>}
        {tab==="Overview"&&<Overview dashboard={dashboard} loading={loading} onScreen={screen}/>}
        {tab==="Cash"&&<section className="panel settings"><div className="sectionTitle"><div><div className="eyebrow">STRATEGY CAPITAL</div><h2>Cash management</h2><p>Opening balance is $10,000. Deposits, withdrawals and reserve movements are recorded in a persistent ledger.</p></div><Wallet size={19}/></div>
          <div className="metricsGrid"><Metric label="TOTAL STRATEGY CASH" value={money(cash?.total_cash??10000)}/><Metric label="AVAILABLE TO INVEST" value={money(cash?.available_cash??10000)}/><Metric label="RESERVED CASH" value={money(cash?.reserved_cash??0)}/><Metric label="LAST CASH UPDATE" value={cash?.updated_at?new Date(cash.updated_at).toLocaleDateString():"Opening balance"}/></div>
          <div className="subsection"><h3>Record a cash movement</h3><p>Deposit adds money, withdrawal removes available cash, reserve moves available cash into your protected reserve, and release makes reserved cash available again.</p>
            <div className="settingsGrid"><Field label="Cash action"><select value={cashAction} onChange={e=>setCashAction(e.target.value)}><option value="deposit">Add cash / deposit</option><option value="withdrawal">Remove cash / withdrawal</option><option value="reserve">Move cash to reserve</option><option value="release">Release reserve to available cash</option></select></Field><Field label="Amount ($)"><input type="number" min="0.01" step="0.01" value={cashAmount} onChange={e=>setCashAmount(e.target.value)}/></Field><Field label="Note (optional)"><input value={cashNote} onChange={e=>setCashNote(e.target.value)} placeholder="e.g. Monthly contribution"/></Field></div>
            <div className="settingsActions"><button className="primaryButton" onClick={submitCash} disabled={cashBusy||!(Number(cashAmount)>0)}>{cashBusy?"Saving…":"Record cash movement"}</button></div>
          </div>
          <div className="subsection"><h3>Cash activity</h3>{cash?.transactions?.length?cash.transactions.map((t:any)=><div className="versionRow" key={t.id}><span><b>{t.action.replaceAll("_"," ").replace(/^./, (x:string)=>x.toUpperCase())} · {money(t.amount)}</b><small>{new Date(t.created_at).toLocaleString()} {t.note?`· ${t.note}`:""}</small></span><span><b>{money(t.total_after-t.reserved_after)} available</b><small>{money(t.reserved_after)} reserved</small></span></div>):<p className="muted">Loading cash history…</p>}</div>
          <div className="riskNote"><ShieldCheck size={16}/>Cash movements are separate from stock purchases. Available cash will be reduced by purchases when trade tracking is enabled; reserves cannot be allocated to recommendations.</div>
        </section>}
        {tab==="Strategy Settings"&&<section className="panel settings">
          <div className="sectionTitle"><div><div className="eyebrow">CONFIGURATION</div><h2>Strategy parameters</h2><p>Changes are saved as a new version. Existing recommendations retain their original version.</p></div><span className={saved?"savedTag":"unsavedTag"}>{saved?"Saved":"Unsaved changes"}</span></div>
          <div className="settingsGrid">
            <Field label="Strategy name"><input value={strategy.name} onChange={e=>update("name",e.target.value)}/></Field>
            <Field label="Investment return window (trading days)"><input type="number" min="5" max="252" value={strategy.horizon_days} onChange={e=>update("horizon_days",+e.target.value)}/></Field>
            <Field label="Model capital ($)"><input type="number" min="100" value={strategy.capital} onChange={e=>update("capital",+e.target.value)}/></Field>
            <Field label="Maximum planned loss (%)"><input type="number" min=".5" max="30" step=".5" value={strategy.max_loss_pct} onChange={e=>update("max_loss_pct",+e.target.value)}/></Field>
            <Field label="Target return (%)"><input type="number" min="1" max="50" step=".5" value={strategy.target_return_pct} onChange={e=>update("target_return_pct",+e.target.value)}/></Field>
            <Field label="Minimum opportunity score"><input type="number" min="0" max="100" value={strategy.min_score} onChange={e=>update("min_score",+e.target.value)}/></Field>
            <Field label="Primary picks"><input type="number" min="1" max="20" value={strategy.primary_count} onChange={e=>update("primary_count",+e.target.value)}/></Field>
            <Field label="Alternates"><input type="number" min="0" max="30" value={strategy.alternate_count} onChange={e=>update("alternate_count",+e.target.value)}/></Field>
            <Field label="Speculative sleeve cap ($)"><input type="number" min="0" value={strategy.speculative_cap} onChange={e=>update("speculative_cap",+e.target.value)}/></Field>
            <Field label="Minimum share price ($)"><input type="number" min=".01" step=".5" value={strategy.min_price} onChange={e=>update("min_price",+e.target.value)}/></Field>
            <Field label="Minimum average daily volume"><input type="number" min="0" step="100000" value={strategy.min_avg_volume} onChange={e=>update("min_avg_volume",+e.target.value)}/></Field>
            <Field label="Maximum ATR / price (%)"><input type="number" min="1" max="50" step=".5" value={strategy.max_atr_pct} onChange={e=>update("max_atr_pct",+e.target.value)}/></Field>
          </div>
          <div className="riskNote"><ShieldCheck size={16}/>The return window controls the period used for projected upside, downside and target calculations. Save the strategy to persist changes. Existing positions should receive proposed target updates for your approval rather than being silently overwritten.</div>
          <div className="subsection optimizerSection"><div className="weightHeading"><div><h3>Automatic strategy optimization</h3><p>Atlas searches historical walk-forward results to find a scoring mix. No manual sliders.</p></div><button className="primaryButton small" onClick={optimizeStrategy} disabled={loading}>{loading?"Optimizing…":"Find optimized settings"}</button></div>
            <div className="weightExplanation">Current scoring profile: {Object.entries(strategy.weights as Record<string,number>).filter(([k,v])=>k!=="quality"&&k!=="valuation"&&v>0).map(([k,v])=>`${k.replace("_"," ")} ${v}%`).join(" · ")}. Market-regime profiles still adapt automatically when screening.</div>
            {optimization&&<div className="optimizationResult"><div className="optimizationTop"><div><span className="eyebrow">HISTORICAL SEARCH RESULT</span><h3>{optimization.profile_name}</h3><p>{optimization.profiles_tested} profiles tested · {optimization.valid_periods} valid forward periods</p></div><span className="savedTag">Ready to apply</span></div>
              <div className="metricsGrid"><Metric label="ANNUALIZED RETURN" value={`${optimization.metrics.annualized_return_pct??"N/A"}%`}/><Metric label="MAX DRAWDOWN" value={`${optimization.metrics.max_drawdown_pct??"N/A"}%`}/><Metric label="WIN RATE" value={`${optimization.metrics.win_rate_pct??"N/A"}%`}/><Metric label="SHARPE" value={optimization.metrics.sharpe??"N/A"}/></div>
              <div className="optimizedWeights">{Object.entries(optimization.weights).filter(([k])=>k!=="quality"&&k!=="valuation").map(([k,v])=><span key={k}><b>{v}%</b>{k.replace("_"," ")}</span>)}</div>
              <h4>Why Atlas chose these settings</h4><ul>{optimization.explanation.map((x,i)=><li key={i}>{x}</li>)}</ul>
              <p className="muted">{optimization.search_method}</p>
              <button className="secondaryButton" onClick={applyOptimization}>Apply optimized settings</button>
              {optimization.caveats.map((x,i)=><p className="muted" key={i}>{x}</p>)}
            </div>}
          </div>
          <div className="subsection"><h3>Stock universe</h3><p>Add symbols you want Atlas to evaluate. Run stock screen to calculate a proposed entry, ATR-based stop, and 2:1 reward-to-risk target for each qualifying ticker. These are research levels, not orders.</p><textarea rows={5} value={tickerText} onChange={e=>{setTickerText(e.target.value);setSaved(false)}}/></div>
          <div className="settingsActions"><button className="secondaryButton" onClick={()=>{setStrategy(defaultStrategy);setTickerText(defaultStrategy.universe.join(", "));setSaved(false)}}>Reset defaults</button><button className="primaryButton" onClick={saveStrategy}><Save size={16}/>Save new strategy version</button></div>
          <div className="subsection"><h3>Saved strategy versions</h3>{versions.length?versions.map(v=><div className="versionRow" key={v.version}><span><b>v{v.version} · {v.name}</b><small>{new Date(v.created_at).toLocaleString()}</small></span><button className="secondaryButton small" onClick={async()=>{const r=await fetch(`${API}/api/strategies/${v.version}`);const d=await r.json();setStrategy(d.strategy);setTickerText(d.strategy.universe.join(", "));setSaved(true)}}>Load</button></div>):<p className="muted">No saved versions yet.</p>}</div>
        </section>}
        {tab==="Backtesting"&&<section className="panel settings"><div className="sectionTitle"><div><div className="eyebrow">HISTORICAL VALIDATION</div><h2>Test the current strategy</h2><p>Uses the selected ticker universe and available historical price data. Results are historical simulations, not forecasts.</p></div></div><button className="primaryButton" onClick={runBacktest} disabled={loading}><BarChart3 size={16}/>Run 2-year backtest</button>{backtest&&<div className="backtestResults"><div className="metricsGrid"><Metric label="TRADES SIMULATED" value={backtest.trades} /><Metric label="WIN RATE" value={`${backtest.win_rate}%`}/><Metric label="AVERAGE RETURN" value={`${backtest.average_return}%`}/><Metric label="MAX DRAWDOWN" value={`${backtest.max_drawdown}%`}/></div><p>{backtest.note}</p><p className="muted">Backtest assumes end-of-day signals, next-session execution, configured stop/target rules, and excludes taxes. Slippage/fees are parameterized estimates.</p></div>}</section>}
        {tab==="Strategy Lab"&&<section className="panel settings">
          <div className="sectionTitle"><div><div className="eyebrow">OUT-OF-SAMPLE VALIDATION</div><h2>Adaptive strategy lab</h2><p>Compares fixed weights against market-regime-aware weights using rolling historical test windows.</p></div><FlaskConical size={19}/></div>
          <p className="muted">The test reserves 126 sessions for signal warm-up, then evaluates non-overlapping 21-session periods. No future data is used to calculate each period's signal.</p>
          <button className="primaryButton" onClick={runStrategyLab} disabled={loading}><FlaskConical size={16}/>{loading?"Testing…":"Run walk-forward comparison"}</button>
          {strategyLab&&<div className="backtestResults">
            <div className="metricsGrid">
              <Metric label="ADAPTIVE TOTAL RETURN" value={strategyLab.adaptive_profile.total_return_pct===null?"N/A":pct(strategyLab.adaptive_profile.total_return_pct)}/>
              <Metric label="FIXED TOTAL RETURN" value={strategyLab.static_profile.total_return_pct===null?"N/A":pct(strategyLab.static_profile.total_return_pct)}/>
              <Metric label="ADAPTIVE MAX DRAWDOWN" value={strategyLab.adaptive_profile.max_drawdown_pct===null?"N/A":pct(strategyLab.adaptive_profile.max_drawdown_pct)}/>
              <Metric label="ADAPTIVE WIN RATE" value={strategyLab.adaptive_profile.win_rate_pct===null?"N/A":`${strategyLab.adaptive_profile.win_rate_pct}%`}/>
            </div>
            <div className="riskLine"><span>SPY benchmark total return</span><b>{strategyLab.benchmark.total_return_pct===null?"N/A":pct(strategyLab.benchmark.total_return_pct)}</b></div>
            <div className="riskLine"><span>Walk-forward periods</span><b>{strategyLab.adaptive_profile.periods}</b></div>
            <div className="riskLine"><span>Higher historical return in this test</span><b>{strategyLab.relative_winner==="adaptive"?"Adaptive profile":"Fixed profile"}</b></div>
            <p>{strategyLab.method}</p>
            <div className="subsection"><h3>Recent validation windows</h3>{strategyLab.folds.slice(-6).reverse().map((f:any)=><div className="versionRow" key={f.signal_date}><span><b>{f.signal_date} · {f.regime}</b><small>Adaptive {f.adaptive_return_pct===null?"N/A":pct(f.adaptive_return_pct)} · Fixed {f.static_return_pct===null?"N/A":pct(f.static_return_pct)} · SPY {pct(f.benchmark_return_pct)}</small></span></div>)}</div>
            {strategyLab.warnings.map((w,i)=><p className="muted" key={i}>{w}</p>)}
          </div>}
          <div className="subsection"><h3>Saved validation history</h3>{labHistory.length?labHistory.map(h=><div className="versionRow" key={h.id}><span><b>{new Date(h.created_at).toLocaleDateString()} · {h.strategy_name}</b><small>Adaptive {h.adaptive_return_pct===null?"N/A":pct(h.adaptive_return_pct)} · Fixed {h.static_return_pct===null?"N/A":pct(h.static_return_pct)} · SPY {h.benchmark_return_pct===null?"N/A":pct(h.benchmark_return_pct)} · {h.periods??"—"} periods</small></span></div>):<p className="muted">No saved validation runs yet.</p>}</div>
        </section>}
        {tab==="Watchlist"&&<section className="panel settings"><div className="sectionTitle"><div><div className="eyebrow">TRACKED SYMBOLS</div><h2>Your screening universe</h2><p>Manage the tickers evaluated by the quantitative engine in Strategy Settings.</p></div></div><div className="tickerCloud">{strategy.universe.map(t=><span key={t}>{t}</span>)}</div><button className="secondaryButton" onClick={()=>setTab("Strategy Settings")}>Edit universe</button></section>}
        <footer><span>ATLAS <b>v0.3.0</b></span><span>Market data: Yahoo Finance via yfinance · daily, unofficial feed</span><span>Informational research only · no automated trading</span></footer>
      </div>
    </main>
  </div>;
}
function Field({label,children}:{label:string;children:any}){return <label className="field"><span>{label}</span>{children}</label>}
function Metric({label,value}:{label:string;value:string|number}){return <div className="miniMetric"><small>{label}</small><b>{value}</b></div>}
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
      <section className="panel"><div className="sectionTitle"><div><div className="eyebrow">TOP RANKED</div><h2>Primary opportunities</h2><p>Sorted by transparent quantitative score.</p></div><TrendingUp size={18}/></div>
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
    <section className="panel tablePanel"><div className="sectionTitle"><div><div className="eyebrow">NEXT-BEST SETUPS</div><h2>Alternates</h2></div></div><div className="candidateList">{dashboard.alternates.map((c,i)=><CandidateRow key={c.ticker} c={c} rank={i+1}/>)}</div></section>
    {dashboard.speculative.length>0&&<section className="panel tablePanel"><div className="sectionTitle"><div><div className="eyebrow">HIGHER RISK</div><h2>Speculative watch</h2><p>Shown separately; not included in core allocation.</p></div></div><div className="candidateList">{dashboard.speculative.map((c,i)=><CandidateRow key={c.ticker} c={c} rank={i+1}/>)}</div></section>}
    {dashboard.warnings.length>0&&<div className="warningBox">{dashboard.warnings.map((w,i)=><p key={i}><CircleAlert size={14}/>{w}</p>)}</div>}
    <div className="dataFoot">Data as of {new Date(dashboard.as_of).toLocaleString()} · {dashboard.data_status} · Quote source may be delayed or unavailable.</div>
  </>;
}
function CandidateRow({c,rank}:{c:Candidate;rank:number}){
  const [expanded,setExpanded]=useState(false);
  const shares=c.recommended_shares??c.shares??0;
  return <div className="candidateWrap"><div className="candidate"><div className="rank">{rank}</div><div className="candidateName"><b>{c.ticker}</b><small>{c.name}</small></div><div className="scoreBox"><b>{c.score.toFixed(0)}</b><small>SCORE</small></div><div className="levels"><span>Entry <b>{money(c.entry)}</b></span><span>Stop <b className="red">{money(c.stop)}</b></span><span>Target <b className="green">{money(c.target)}</b></span></div><div className="candidateStats"><b>{c.reward_risk.toFixed(2)}R</b><small>Reward / risk</small></div><div className="candidateStats"><b>{shares}</b><small>Shares</small></div><div className="candidateStats"><b>{money(c.planned_loss)}</b><small>Planned risk</small></div></div>
    <button className="researchToggle" onClick={()=>setExpanded(v=>!v)}>{expanded?"Hide research details":"Why selected · buying checklist · position size"}<ChevronDown size={14}/></button>
    {expanded&&<div className="researchDetails"><div className="companyProfile"><span>{c.sector||"Company"}</span><p>{c.company_description||"Company profile is not yet available in Atlas."}</p></div><p className="researchSummary">{c.selection_summary||`${c.ticker} ranked with a ${c.score.toFixed(1)} composite score.`}</p>
      <div className="researchColumns"><div><h4>Why it was selected</h4><ul>{(c.why_selected||[]).map((x,i)=><li key={i}>{x}</li>)}</ul></div><div><h4>What to check before buying</h4><ul>{(c.before_buy||[]).map((x,i)=><li key={i}>{x}</li>)}</ul></div></div>
      <div className="sharePlan"><div><span>Recommended whole shares</span><b>{shares}</b></div><div><span>Estimated position cost</span><b>{money(c.position_cost??c.allocation)}</b></div><div><span>Planned stop risk</span><b>{money(c.planned_loss)}</b></div><p>{c.share_rationale||(c.category==="Alternate"?"Alternate only; share size is calculated if promoted to a primary position.":"Position size is constrained by the strategy risk budget and available capital.")}</p></div>
      {(c.risk_notes||[]).map((x,i)=><p className="muted" key={i}>{x}</p>)}
    </div>}</div>;
}

export default App;
