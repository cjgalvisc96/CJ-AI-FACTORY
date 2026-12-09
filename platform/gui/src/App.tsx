import { useEffect, useState } from "react";
import { api, ApiError, session, type Me } from "./api";
import { useRoute } from "./hooks";
import { Approvals } from "./views/Approvals";
import { Board } from "./views/Board";
import { Environments } from "./views/Environments";
import { Findings } from "./views/Findings";
import { Governance } from "./views/Governance";
import { Login } from "./views/Login";
import { Metrics } from "./views/Metrics";
import { UseCaseDetail } from "./views/UseCaseDetail";

const NAV = [
  ["/", "Pipeline"],
  ["/approvals", "Approvals"],
  ["/environments", "Environments"],
  ["/findings", "Findings"],
  ["/governance", "Autonomy & policy"],
  ["/metrics", "Metrics"],
] as const;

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
    if (session.get()) void load();
    else setChecked(true);
  }, []);

  if (!checked) return null;
  if (!me) return <Login onDone={load} />;

  const section = "/" + (route.split("/")[1] ?? "");
  const view = route.startsWith("/usecases/") ? (
    <UseCaseDetail id={route.slice("/usecases/".length)} me={me} />
  ) : section === "/approvals" ? (
    <Approvals />
  ) : section === "/environments" ? (
    <Environments />
  ) : section === "/findings" ? (
    <Findings />
  ) : section === "/governance" ? (
    <Governance me={me} />
  ) : section === "/metrics" ? (
    <Metrics />
  ) : (
    <Board />
  );

  return (
    <div className="shell">
      <aside>
        <div className="brand">
          <span className="logo">CJ</span>
          <div>
            <b>AI Factory</b>
            <small>{me.environment}</small>
          </div>
        </div>
        <nav>
          {NAV.map(([path, label]) => (
            <a key={path} href={`#${path}`} className={(route.startsWith("/usecases/") ? "/" : section) === path ? "active" : ""}>
              {label}
            </a>
          ))}
        </nav>
        <div className="who">
          <b>{me.id}</b>
          <small>{me.groups.join(", ") || "no groups"}</small>
          <button
            className="link"
            onClick={() => {
              session.clear();
              setMe(null);
              go("/");
            }}
          >
            Sign out
          </button>
        </div>
      </aside>
      <main>{view}</main>
    </div>
  );
}
