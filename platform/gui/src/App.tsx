import { useEffect, useState } from "react";
import { api, ApiError, session, type Me } from "./api";
import { usePolled, useRoute } from "./hooks";
import { Icon } from "./ui";
import { Findings } from "./views/Findings";
import { Governance } from "./views/Governance";
import { Insights } from "./views/Insights";
import { Integrations } from "./views/Integrations";
import { Login } from "./views/Login";
import { Work } from "./views/Work";
import { Workflows } from "./views/Workflows";

const NAV = [
  ["/", "Work", "work"],
  ["/findings", "Signals", "pulse"],
  ["/integrations", "Integrations", "plug"],
  ["/workflows", "Workflows", "flow"],
  ["/governance", "Policy", "shield"],
  ["/insights", "Insights", "chart"],
] as const;

const THEME_KEY = "factory.theme";
const initialTheme = () => localStorage.getItem(THEME_KEY) ?? (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");

function Rail({ me, active, onSignOut }: { me: Me; active: string; onSignOut: () => void }) {
  const [theme, setTheme] = useState(initialTheme);
  const waiting = usePolled(api.approvals, [], 8000).data?.filter((g) => g.canDecide).length ?? 0;

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem(THEME_KEY, theme);
  }, [theme]);

  return (
    <aside className="rail">
      <a className="mark" href="#/" title={`CJ AI Factory · ${me.environment}`}>
        <span />
        <span />
        <span />
      </a>
      <nav>
        {NAV.map(([path, label, icon]) => (
          <a key={path} href={`#${path}`} className={active === path ? "active" : ""}>
            <Icon name={icon} size={20} />
            <span>{label}</span>
            {path === "/" && waiting > 0 && <b className="count" title="Waiting for your decision">{waiting}</b>}
          </a>
        ))}
      </nav>
      <div className="rail-foot">
        <button className="ghost" title={theme === "dark" ? "Switch to light" : "Switch to dark"} onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
          <Icon name={theme === "dark" ? "sun" : "moon"} />
        </button>
        <span className="avatar" title={`${me.id}\n${me.groups.join(", ") || "no groups"}`}>
          {me.id.slice(0, 2).toUpperCase()}
        </span>
        <button className="ghost" title="Sign out" onClick={onSignOut}>
          <Icon name="out" />
        </button>
      </div>
    </aside>
  );
}

export function App() {
  const [route] = useRoute();
  const [me, setMe] = useState<Me | null>(null);
  const [checked, setChecked] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const load = () =>
    api
      .me()
      .then(setMe)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 403) session.clear();
        setMe(null);
      })
      .finally(() => setChecked(true));

  useEffect(() => {
    document.documentElement.dataset.theme = initialTheme();
    void session
      .complete()
      .catch((e) => setProblem(e instanceof Error ? e.message : String(e)))
      .then(() => (session.signedIn() ? load() : setChecked(true)));
  }, []);

  if (!checked) return null;
  if (!me) return <Login problem={problem} />;

  const selected = route.startsWith("/usecases/") ? route.slice("/usecases/".length) : null;
  const first = "/" + (route.split("/")[1] ?? "");
  // Old addresses of the Decide and Running pages open Work on the matching filter.
  const preset = { "/approvals": "decide", "/environments": "live" }[first];
  const section = selected || preset ? "/" : first;
  const view =
    section === "/findings" ? (
      <Findings />
    ) : section === "/governance" ? (
      <Governance me={me} />
    ) : section === "/integrations" ? (
      <Integrations me={me} />
    ) : section === "/workflows" ? (
      <Workflows me={me} />
    ) : section === "/insights" ? (
      <Insights />
    ) : (
      <Work key={preset ?? "work"} me={me} selected={selected} preset={preset} />
    );

  return (
    <div className="shell">
      <Rail
        me={me}
        active={section}
        onSignOut={() => void session.end()}
      />
      <main>{view}</main>
    </div>
  );
}
