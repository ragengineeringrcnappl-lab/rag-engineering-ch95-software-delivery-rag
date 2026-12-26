import React, { useState } from "react";
import { control } from "./api.js";
import Ask from "./pages/Ask.jsx";
import Repositories from "./pages/Repositories.jsx";
import Incident from "./pages/Incident.jsx";
import Access from "./pages/Access.jsx";
import Audit from "./pages/Audit.jsx";
import ApiReference from "./pages/ApiReference.jsx";
import KnowledgeBase from "./pages/KnowledgeBase.jsx";
import CheckUnderstanding from "./pages/CheckUnderstanding.jsx";

export const DEMO_USERS = [
  { id: "dev-ana", label: "Ana Lopez · Developer (staging only)" },
  { id: "sre-kofi", label: "Kofi Mensah · SRE" },
  { id: "api-mei", label: "Mei Tan · API owner" },
  { id: "ic-rivera", label: "Dana Rivera · Incident commander" },
  { id: "sec-volkov", label: "Ivan Volkov · Security engineer" },
  { id: "mgr-tan", label: "Li Tan · Engineering manager" },
  { id: "admin-okoro", label: "Ruth Okoro · Platform admin" },
  { id: "ext-partner", label: "Partner engineer (tenant not enabled)" },
];

const MENU = [
  { key: "ask", label: "Ask the assistant", icon: "◎" },
  { key: "repos", label: "Repositories & indexing", icon: "⇊" },
  { key: "incident", label: "Incident alignment", icon: "∿" },
  { key: "access", label: "Access & policy", icon: "⛨" },
  { key: "audit", label: "Audit trail", icon: "☰" },
  { key: "api", label: "API reference", icon: "</>" },
];

const KB_MENU = [
  { key: "kb-about", label: "About this Project", icon: "ⓘ" },
  { key: "kb-glossary", label: "Term Glossary", icon: "Aa" },
  { key: "kb-tools", label: "Tools & Frameworks", icon: "⚙" },
  { key: "kb-code", label: "Explain the Code", icon: "{ }" },
];

export default function App() {
  const [view, setView] = useState("ask");
  const [userId, setUserId] = useState("dev-ana");
  const [session, setSession] = useState(null);
  const [loginError, setLoginError] = useState("");
  const [menuOpen, setMenuOpen] = useState(true);

  async function signIn(id) {
    setUserId(id);
    const res = await control.login(id);
    if (res.ok) {
      setSession(res.data);
      setLoginError("");
    } else {
      setSession(null);
      setLoginError(res.data?.detail || "login failed");
    }
  }

  React.useEffect(() => { signIn("dev-ana"); }, []);

  const roles = session?.roles || [];
  const canAdmin = roles.includes("platform_admin");
  const canAudit = roles.includes("security_engineer") || canAdmin;
  const kbActive = view.startsWith("kb-");

  function Item({ item }) {
    return (
      <button className={`nav-item ${view === item.key ? "active" : ""}`} onClick={() => setView(item.key)}>
        <span className="nav-icon">{item.icon}</span>
        <span>{item.label}</span>
      </button>
    );
  }

  return (
    <div className={`app ${menuOpen ? "" : "collapsed"}`}>
      <aside className="side">
        <div className="brand">Software <span>Delivery</span> RAG</div>
        <div className="menu-label">Workspace</div>
        {MENU.map((item) => <Item key={item.key} item={item} />)}

        <div className="menu-label">Knowledge Base</div>
        <div className={`kb-group ${kbActive ? "open" : ""}`}>
          {KB_MENU.map((item) => <Item key={item.key} item={item} />)}
        </div>

        <div className="menu-bottom">
          <button className={`nav-item ${view === "check" ? "active" : ""}`} onClick={() => setView("check")}>
            <span className="nav-icon">✓</span>
            <span>Check My Understanding</span>
          </button>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <button className="ghost" onClick={() => setMenuOpen(!menuOpen)} aria-label="toggle menu">☰</button>
          <div className="signin">
            <select value={userId} onChange={(e) => signIn(e.target.value)} aria-label="demo identity">
              {DEMO_USERS.map((u) => <option key={u.id} value={u.id}>{u.label}</option>)}
            </select>
            {session ? (
              <span className="chip">{session.display_name} · {roles.join(", ")} · {session.tenant_id}</span>
            ) : (
              <span className="chip warn">{loginError || "signing in…"}</span>
            )}
            <span className="chip subtle"><a href="http://localhost:8108/docs" target="_blank" rel="noreferrer">Control Swagger</a></span>
            <span className="chip subtle"><a href="http://localhost:8109/docs" target="_blank" rel="noreferrer">Data Swagger</a></span>
          </div>
        </header>

        <main className="content" key={view}>
          {view === "ask" && <Ask session={session} />}
          {view === "repos" && <Repositories session={session} canAdmin={canAdmin} canAudit={canAudit} />}
          {view === "incident" && <Incident session={session} />}
          {view === "access" && <Access session={session} canAdmin={canAdmin} canAudit={canAudit} />}
          {view === "audit" && <Audit session={session} canAudit={canAudit} />}
          {view === "api" && <ApiReference session={session} />}
          {kbActive && <KnowledgeBase section={view} />}
          {view === "check" && <CheckUnderstanding />}
        </main>
      </div>
    </div>
  );
}
