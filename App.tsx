import { useEffect, useMemo, useState } from "react";
import {
  Activity, BarChart3, Bookmark, Check, ChevronDown, CircleAlert, LayoutDashboard,
  Database, RefreshCw, Save, ShieldCheck, SlidersHorizontal, TrendingUp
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
};
type Dashboard = {
  data_status: string; as_of: string; strategy: Strategy;
  primary: Candidate[]; alternates: Candidate[]; speculative: Candidate[];
  summary: { screened: number; qualified: number; allocated: number; reserve: number; planned_loss: number; target_profit: number };
  warnings: string[];
};
const API = (import.meta as any).env?.VITE_API_URL || "";
const defaultStrategy: Strategy = {
  name: "Two-Month Core Strategy", horizon_days: 42, capital: 10000,
  max_loss_pct: 5, target_return_pct: 5, primary_count: 5,
  alternate_count: 5, speculative_cap: 300, min_price: 5,
  min_avg_volume: 500000, max_atr_pct: 8, min_score: 55,
  weights: { momentum: 25, relative_strength: 20, quality: 20, valuation: 15, risk: 10, liquidity: 10 },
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
  const [error,setError] = useState("");

  const load = async () => {
    setLoading(true); setError("");
    try {
      const r = await fetch(`${API}/api/dashboard`);
      if (!r.ok) throw new Error(await r.text());
      const d = await r.json(); setStrategy(d.strategy); setTickerText(d.strategy.universe.join(", "));
      setDashboard(d); setMessage(d.data_status === "daily_unofficial" ? "Latest available daily quotes retrieved from Yahoo Finance via yfinance (unofficial; not an intraday feed)." : d.data_status === "not_run" ? "Ready to screen. Market data is requested only when you select Run stock screen." : "No usable quotes available. Yahoo Finance may be rate-limiting requests.");
    } catch(e:any) { setError(e.message || "Unable to load Atlas."); }
    finally { setLoading(false); }
  };
  const screen = async () => {
    setLoading(true); setError("");
    try {
      const r = await fetch(`${API}/api/screen`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({strategy})});
      const d = await r.json(); if(!r.ok) throw new Error(d.detail || "Screen failed.");
      setDashboard(d); setMessage(`Screen complete · ${d.summary.screened} symbols checked · ${d.summary.qualified} qualified.`);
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
  useEffect(()=>{load();getVersions();},[]);
  const nav=[["Overview",LayoutDashboard],["Strategy Settings",SlidersHorizontal],["Backtesting",BarChart3],["Watchlist",Bookmark]] as const;
  const update=(key:keyof Strategy,value:any)=>{setStrategy(s=>({...s,[key]:value}));setSaved(false);};
  const updateWeight=(key:string,value:number)=>{setStrategy(s=>({...s,weights:{...s.weights,[key]:value}}));setSaved(false);};
  const totalWeight=Object.values(strategy.weights).reduce((a,b)=>a+b,0);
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
        <div className="notice"><span><i/> {message}</span><span>Two-month default strategy</span></div>
        {error&&<div className="error"><CircleAlert size={16}/>{error}</div>}
        {tab==="Overview"&&<Overview dashboard={dashboard} loading={loading} onScreen={screen}/>}
        {tab==="Strategy Settings"&&<section className="panel settings">
          <div className="sectionTitle"><div><div className="eyebrow">CONFIGURATION</div><h2>Strategy parameters</h2><p>Changes are saved as a new version. Existing recommendations retain their original version.</p></div><span className={saved?"savedTag":"unsavedTag"}>{saved?"Saved":"Unsaved changes"}</span></div>
          <div className="settingsGrid">
            <Field label="Strategy name"><input value={strategy.name} onChange={e=>update("name",e.target.value)}/></Field>
            <Field label="Investment horizon (trading days)"><input type="number" min="5" max="252" value={strategy.horizon_days} onChange={e=>update("horizon_days",+e.target.value)}/></Field>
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
          <div className="subsection"><h3>Scoring weights</h3><p>Weights must total 100%. Each factor is normalized to a 0–100 score.</p>
            {Object.entries(strategy.weights).map(([k,v])=><div className="weightRow" key={k}><label>{k.replace("_"," ")}</label><input type="range" min="0" max="60" value={v} onChange={e=>updateWeight(k,+e.target.value)}/><b>{v}%</b></div>)}
            <div className={`weightTotal ${totalWeight===100?"ok":"bad"}`}>Total weight: {totalWeight}% {totalWeight===100?"✓":"— must equal 100%"}</div>
          </div>
          <div className="subsection"><h3>Stock universe</h3><p>Comma- or line-separated ticker symbols. Import a larger US-listed universe here as a CSV-derived list.</p><textarea rows={5} value={tickerText} onChange={e=>{setTickerText(e.target.value);setSaved(false)}}/></div>
          <div className="settingsActions"><button className="secondaryButton" onClick={()=>{setStrategy(defaultStrategy);setTickerText(defaultStrategy.universe.join(", "));setSaved(false)}}>Reset defaults</button><button className="primaryButton" disabled={totalWeight!==100} onClick={saveStrategy}><Save size={16}/>Save new strategy version</button></div>
          <div className="subsection"><h3>Saved strategy versions</h3>{versions.length?versions.map(v=><div className="versionRow" key={v.version}><span><b>v{v.version} · {v.name}</b><small>{new Date(v.created_at).toLocaleString()}</small></span><button className="secondaryButton small" onClick={async()=>{const r=await fetch(`${API}/api/strategies/${v.version}`);const d=await r.json();setStrategy(d.strategy);setTickerText(d.strategy.universe.join(", "));setSaved(true)}}>Load</button></div>):<p className="muted">No saved versions yet.</p>}</div>
        </section>}
        {tab==="Backtesting"&&<section className="panel settings"><div className="sectionTitle"><div><div className="eyebrow">HISTORICAL VALIDATION</div><h2>Test the current strategy</h2><p>Uses the selected ticker universe and available historical price data. Results are historical simulations, not forecasts.</p></div></div><button className="primaryButton" onClick={runBacktest} disabled={loading}><BarChart3 size={16}/>Run 2-year backtest</button>{backtest&&<div className="backtestResults"><div className="metricsGrid"><Metric label="TRADES SIMULATED" value={backtest.trades} /><Metric label="WIN RATE" value={`${backtest.win_rate}%`}/><Metric label="AVERAGE RETURN" value={`${backtest.average_return}%`}/><Metric label="MAX DRAWDOWN" value={`${backtest.max_drawdown}%`}/></div><p>{backtest.note}</p><p className="muted">Backtest assumes end-of-day signals, next-session execution, configured stop/target rules, and excludes taxes. Slippage/fees are parameterized estimates.</p></div>}</section>}
        {tab==="Watchlist"&&<section className="panel settings"><div className="sectionTitle"><div><div className="eyebrow">TRACKED SYMBOLS</div><h2>Your screening universe</h2><p>Manage the tickers evaluated by the quantitative engine in Strategy Settings.</p></div></div><div className="tickerCloud">{strategy.universe.map(t=><span key={t}>{t}</span>)}</div><button className="secondaryButton" onClick={()=>setTab("Strategy Settings")}>Edit universe</button></section>}
        <footer><span>ATLAS <b>v0.2.0</b></span><span>Market data: Yahoo Finance via yfinance · daily, unofficial feed</span><span>Informational research only · no automated trading</span></footer>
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
function CandidateRow({c,rank}:{c:Candidate;rank:number}){return <div className="candidate"><div className="rank">{rank}</div><div className="candidateName"><b>{c.ticker}</b><small>{c.name}</small></div><div className="scoreBox"><b>{c.score.toFixed(0)}</b><small>SCORE</small></div><div className="levels"><span>Entry <b>{money(c.entry)}</b></span><span>Stop <b className="red">{money(c.stop)}</b></span><span>Target <b className="green">{money(c.target)}</b></span></div><div className="candidateStats"><b>{c.reward_risk.toFixed(2)}R</b><small>Reward / risk</small></div><div className="candidateStats"><b>{c.shares}</b><small>Shares</small></div><div className="candidateStats"><b>{money(c.planned_loss)}</b><small>Planned risk</small></div></div>}

export default App;
