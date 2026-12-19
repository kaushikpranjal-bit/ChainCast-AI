import { CheckCircle2, MailCheck, Sparkles } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { api } from '../api/client';
import type { Me, PublicConfig } from '../api/types';
import { useAuth } from '../auth/AuthContext';
import { AuthShell, FormError, PasswordInput, tokenFromHash, useFormErrors } from '../components/AuthLayout';
import { Button, Field } from '../components/ui';
import { useApi } from '../lib/useApi';

const MIN_PASSWORD = 10;

/** Only same-site paths are honoured, so a crafted link can't bounce people elsewhere. */
export function safeNext(raw: string | null): string {
  if (!raw || !raw.startsWith('/') || raw.startsWith('//') || raw.startsWith('/\\')) return '/';
  return raw;
}

function DemoButton({ next = '/', label = 'Explore with sample data' }: { next?: string; label?: string }) {
  const { setMe } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const start = async () => {
    setBusy(true);
    setError(null);
    try {
      setMe(await api.post<Me>('/api/demo'));
      navigate(next, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not start the demo');
      setBusy(false);
    }
  };
  return (
    <div className="stack" style={{ gap: 8 }}>
      <Button className="btn-block" icon={<Sparkles size={16} />} loading={busy} onClick={start}>
        {busy ? 'Preparing sample shop…' : label}
      </Button>
      <FormError message={error} />
    </div>
  );
}

export function LoginPage() {
  const { status, setMe } = useAuth();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const config = useApi<PublicConfig>('/api/auth/config');
  const errors = useFormErrors();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const next = safeNext(params.get('next'));

  if (status === 'signed-in') return <Navigate to={next} replace />;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    errors.clear();
    setBusy(true);
    try {
      setMe(await api.post<Me>('/api/auth/login', { email, password }));
      navigate(next, { replace: true });
    } catch (err) {
      errors.fromError(err);
      setBusy(false);
    }
  };

  return (
    <AuthShell
      title="Sign in"
      subtitle="Stock, sales and reorders for your business, in one place."
      footer={
        config.data?.signup_enabled !== false && (
          <>
            New to ChainCast? <Link to="/signup">Create a free account</Link>
          </>
        )
      }
    >
      <form className="stack" onSubmit={submit} noValidate>
        <FormError message={errors.form} />
        <Field label="Email" htmlFor="login-email" error={errors.fields.email}>
          <input
            id="login-email"
            className="input"
            type="email"
            autoComplete="email"
            inputMode="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </Field>
        <Field label="Password" htmlFor="login-password" error={errors.fields.password}>
          <PasswordInput
            id="login-password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        <div className="auth-row">
          <Link to="/forgot-password">Forgot password?</Link>
        </div>
        <Button type="submit" variant="primary" className="btn-block" loading={busy}>
          Sign in
        </Button>
      </form>
      {config.data?.demo_enabled && (
        <>
          <div className="auth-divider">
            <span>or</span>
          </div>
          <DemoButton next={next} />
          <p className="xs muted auth-note">A private copy of a sample shop, deleted after 24 hours. No sign-up needed.</p>
        </>
      )}
    </AuthShell>
  );
}

export function SignupPage() {
  const { status, setMe, me } = useAuth();
  const navigate = useNavigate();
  const config = useApi<PublicConfig>('/api/auth/config');
  const errors = useFormErrors();
  const [form, setForm] = useState({ full_name: '', email: '', password: '' });
  const [busy, setBusy] = useState(false);

  if (status === 'signed-in' && !me?.user.is_demo) return <Navigate to="/" replace />;

  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm((f) => ({ ...f, [key]: e.target.value }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const local: Record<string, string> = {};
    if (!form.full_name.trim()) local.full_name = 'Enter your name';
    if (!/^\S+@\S+\.\S+$/.test(form.email.trim())) local.email = 'Enter a valid email address';
    if (form.password.length < MIN_PASSWORD) local.password = `Use at least ${MIN_PASSWORD} characters`;
    if (Object.keys(local).length) {
      errors.setFields(local);
      return;
    }
    errors.clear();
    setBusy(true);
    try {
      setMe(await api.post<Me>('/api/auth/signup', form));
      navigate('/onboarding', { replace: true });
    } catch (err) {
      errors.fromError(err);
      setBusy(false);
    }
  };

  if (config.data && !config.data.signup_enabled) {
    return (
      <AuthShell title="Sign-ups are closed" footer={<Link to="/login">Back to sign in</Link>}>
        <p className="muted">New accounts can't be created on this server. Ask your business owner for an invitation.</p>
      </AuthShell>
    );
  }

  return (
    <AuthShell
      title="Create your account"
      subtitle="Free to use. You'll set up your business next."
      footer={
        <>
          Already have an account? <Link to="/login">Sign in</Link>
        </>
      }
    >
      <form className="stack" onSubmit={submit} noValidate>
        <FormError message={errors.form} />
        <Field label="Your name" htmlFor="su-name" error={errors.fields.full_name}>
          <input id="su-name" className="input" autoComplete="name" value={form.full_name} onChange={set('full_name')} />
        </Field>
        <Field label="Email" htmlFor="su-email" error={errors.fields.email}>
          <input
            id="su-email"
            className="input"
            type="email"
            inputMode="email"
            autoComplete="email"
            value={form.email}
            onChange={set('email')}
          />
        </Field>
        <Field
          label="Password"
          htmlFor="su-password"
          error={errors.fields.password}
          hint={`At least ${MIN_PASSWORD} characters. A short sentence works well.`}
        >
          <PasswordInput id="su-password" autoComplete="new-password" value={form.password} onChange={set('password')} />
        </Field>
        <Button type="submit" variant="primary" className="btn-block" loading={busy}>
          Create account
        </Button>
      </form>
    </AuthShell>
  );
}

export function ForgotPasswordPage() {
  const config = useApi<PublicConfig>('/api/auth/config');
  const errors = useFormErrors();
  const [email, setEmail] = useState('');
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) {
      errors.setFields({ email: 'Enter a valid email address' });
      return;
    }
    errors.clear();
    setBusy(true);
    try {
      await api.post('/api/auth/forgot-password', { email });
      setSent(true);
    } catch (err) {
      errors.fromError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title="Reset your password" footer={<Link to="/login">Back to sign in</Link>}>
      {sent ? (
        <div className="auth-done">
          <MailCheck size={28} aria-hidden />
          <p>
            If an account exists for <strong>{email}</strong>, a reset link is on its way. It works for 30 minutes.
          </p>
          {config.data && !config.data.email_enabled && (
            <p className="small muted">
              This server isn't set up to send email yet. Ask the person who runs ChainCast for your business to reset your
              password from the server.
            </p>
          )}
        </div>
      ) : (
        <form className="stack" onSubmit={submit} noValidate>
          <p className="muted small" style={{ margin: 0 }}>
            Enter the email you sign in with and we'll send you a link to choose a new password.
          </p>
          <FormError message={errors.form} />
          <Field label="Email" htmlFor="fp-email" error={errors.fields.email}>
            <input
              id="fp-email"
              className="input"
              type="email"
              inputMode="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </Field>
          <Button type="submit" variant="primary" className="btn-block" loading={busy}>
            Send reset link
          </Button>
        </form>
      )}
    </AuthShell>
  );
}

export function ResetPasswordPage() {
  const [token] = useState(tokenFromHash);
  const errors = useFormErrors();
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (password.length < MIN_PASSWORD) {
      errors.setFields({ password: `Use at least ${MIN_PASSWORD} characters` });
      return;
    }
    if (password !== confirm) {
      errors.setFields({ confirm: "Passwords don't match" });
      return;
    }
    errors.clear();
    setBusy(true);
    try {
      await api.post('/api/auth/reset-password', { token, password });
      window.history.replaceState(null, '', window.location.pathname);
      setDone(true);
    } catch (err) {
      errors.fromError(err);
    } finally {
      setBusy(false);
    }
  };

  if (!token) {
    return (
      <AuthShell title="Link incomplete" footer={<Link to="/forgot-password">Request a new link</Link>}>
        <p className="muted">This reset link is missing its code. Open the link from your email again, or request a new one.</p>
      </AuthShell>
    );
  }

  return (
    <AuthShell title="Choose a new password" footer={<Link to="/login">Back to sign in</Link>}>
      {done ? (
        <div className="auth-done">
          <CheckCircle2 size={28} aria-hidden />
          <p>Your password has been changed and other devices have been signed out.</p>
          <Link className="btn btn-primary btn-block" to="/login">
            Sign in
          </Link>
        </div>
      ) : (
        <form className="stack" onSubmit={submit} noValidate>
          <FormError message={errors.form} />
          <Field
            label="New password"
            htmlFor="rp-password"
            error={errors.fields.password}
            hint={`At least ${MIN_PASSWORD} characters`}
          >
            <PasswordInput
              id="rp-password"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          <Field label="Repeat new password" htmlFor="rp-confirm" error={errors.fields.confirm}>
            <PasswordInput
              id="rp-confirm"
              autoComplete="new-password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
            />
          </Field>
          <Button type="submit" variant="primary" className="btn-block" loading={busy}>
            Save new password
          </Button>
        </form>
      )}
    </AuthShell>
  );
}
