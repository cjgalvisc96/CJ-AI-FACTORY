import { useState, type FormEvent } from "react";
import { api } from "../api";
import { Problem } from "../ui";

export function Login({ onDone }: { onDone: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    try {
      await api.login(email, password);
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="login">
      <form onSubmit={submit}>
        <div className="brand">
          <span className="mark">
            <span />
            <span />
            <span />
          </span>
          <div>
            <b>CJ AI Factory</b>
            <small>Sign in with your factory account</small>
          </div>
        </div>
        <label>
          E-mail
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoFocus required />
        </label>
        <label>
          Password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </label>
        <Problem message={error} />
        <button className="primary" type="submit">
          Sign in
        </button>
      </form>
    </div>
  );
}
