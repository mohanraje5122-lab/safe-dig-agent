import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { FileSearch, ShieldCheck, Workflow } from "lucide-react";
import { useAuth } from "../auth.jsx";

export default function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await login(email, password);
      navigate("/");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login">
      <section className="login-hero">
        <div className="brand big"><span className="logo">▲</span><b>SafeDig Agent</b></div>
        <h1>Utility plans, read and checked before anyone picks up a spade.</h1>
        <ul>
          <li><Workflow size={20} /><span>Mail and folders flow straight into a multi-agent pipeline</span></li>
          <li><FileSearch size={20} /><span>Every map page is scanned for pipelines, cables and warnings</span></li>
          <li><ShieldCheck size={20} /><span>People confirm the answers until the results earn full automation</span></li>
        </ul>
      </section>
      <section className="login-panel">
        <form onSubmit={submit} className="login-form">
          <h2>Sign in</h2>
          <p className="muted">Use your work email and password.</p>
          {error && <div className="alert err" role="alert">{error}</div>}
          <label className="field"><span>Email</span><input type="email" autoComplete="username" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} /></label>
          <label className="field"><span>Password</span><input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
          <button className="btn primary block" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        </form>
      </section>
    </div>
  );
}
