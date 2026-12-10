import { useState } from "react";
import { session } from "../api";
import { Problem } from "../ui";

export function Login({ problem }: { problem: string | null }) {
  const [error, setError] = useState(problem);
  const [leaving, setLeaving] = useState(false);

  const signIn = () => {
    setLeaving(true);
    session.begin().catch((e) => {
      setLeaving(false);
      setError(e instanceof Error ? e.message : String(e));
    });
  };

  return (
    <div className="login">
      <form onSubmit={(event) => (event.preventDefault(), signIn())}>
        <div className="brand">
          <span className="mark">
            <span />
            <span />
            <span />
          </span>
          <div>
            <b>CJ AI Factory</b>
            <small>One account for the factory and its tools</small>
          </div>
        </div>
        <Problem message={error} />
        <button className="primary" type="submit" disabled={leaving} autoFocus>
          Sign in with single sign-on
        </button>
      </form>
    </div>
  );
}
