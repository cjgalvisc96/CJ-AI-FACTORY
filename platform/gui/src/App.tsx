import { useEffect, useState } from "react";
import { api, ApiError, session, type Me } from "./api";
import { usePolled, useRoute } from "./hooks";
import { Icon } from "./ui";
import { Approvals } from "./views/Approvals";
import { Environments } from "./views/Environments";
import { Findings } from "./views/Findings";
import { Governance } from "./views/Governance";
import { Insights } from "./views/Insights";
import { Login } from "./views/Login";
import { Work } from "./views/Work";

const NAV = [
  ["/", "Work", "work"],
  ["/approvals", "Decide", "inbox"],
  ["/environments", "Running", "layers"],
  ["/findings", "Signals", "pulse"],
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
            {path === "/approvals" && waiting > 0 && <b className="count">{waiting}</b>}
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
  const [route, go] = useRoute();
  const [me, setMe] = useState<Me | null>(null);
  const [checked, setChecked] = useState(false);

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
    if (session.get()) void load();
    else setChecked(true);
  }, []);

  if (!checked) return null;
  if (!me) return <Login onDone={load} />;

  const selected = route.startsWith("/usecases/") ? route.slice("/usecases/".length) : null;
  const section = selected ? "/" : "/" + (route.split("/")[1] ?? "");
  const view =
    section === "/approvals" ? (
      <Approvals />
    ) : section === "/environments" ? (
      <Environments />
    ) : section === "/findings" ? (
      <Findings />
    ) : section === "/governance" ? (
      <Governance me={me} />
    ) : section === "/insights" ? (
      <Insights />
    ) : (
      <Work me={me} selected={selected} />
    );

  return (
    <div className="shell">
      <Rail
        me={me}
        active={section}
        onSignOut={() => {
          session.clear();
          setMe(null);
          go("/");
        }}
      />
      <main>{view}</main>
    </div>
  );
}
