import { Users } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ApiError, api } from '../api/client';
import type { InvitationInfo, Me } from '../api/types';
import { ROLE_LABEL, useAuth } from '../auth/AuthContext';
import { AuthShell, FormError, PasswordInput, tokenFromHash, useFormErrors } from '../components/AuthLayout';
import { Button, Field, LoadingBlock } from '../components/ui';

const ROLE_SUMMARY = {
  owner: 'full access, including team and business settings',
  manager: 'manage products, suppliers, purchasing and reports',
  staff: 'record sales, count stock and receive deliveries',
} as const;

export function InvitePage() {
  const { me, status, setMe, signOut } = useAuth();
  const navigate = useNavigate();
  const [token] = useState(tokenFromHash);
  const [info, setInfo] = useState<InvitationInfo | null>(null);
  const [lookupError, setLookupError] = useState<string | null>(null);
  const errors = useFormErrors();
  const [form, setForm] = useState({ full_name: '', password: '' });
  const [loginPassword, setLoginPassword] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!token) return;
    api
      .post<InvitationInfo>('/api/invitations/lookup', { token })
      .then(setInfo)
      .catch((err: unknown) => setLookupError(err instanceof ApiError ? err.message : 'Could not open this invitation'));
  }, [token]);

  const finish = (next: Me) => {
    window.history.replaceState(null, '', window.location.pathname);
    setMe(next);
    navigate('/', { replace: true });
  };

  const accept = async (body: Record<string, string> = {}) => {
    errors.clear();
    setBusy(true);
    try {
      // A demo visitor's session belongs to the throwaway demo identity; leave it first.
      if (me?.user.is_demo) await api.post('/api/auth/logout');
      finish(await api.post<Me>('/api/invitations/accept', { token, ...body }));
    } catch (err) {
      errors.fromError(err);
      setBusy(false);
    }
  };

  const signInAndAccept = async (e: FormEvent) => {
    e.preventDefault();
    if (!info) return;
    errors.clear();
    setBusy(true);
    try {
      setMe(await api.post<Me>('/api/auth/login', { email: info.email, password: loginPassword }));
      finish(await api.post<Me>('/api/invitations/accept', { token }));
    } catch (err) {
      errors.fromError(err);
      setBusy(false);
    }
  };

  const createAndAccept = (e: FormEvent) => {
    e.preventDefault();
    const local: Record<string, string> = {};
    if (!form.full_name.trim()) local.full_name = 'Enter your name';
    if (form.password.length < 10) local.password = 'Use at least 10 characters';
    if (Object.keys(local).length) {
      errors.setFields(local);
      return;
    }
    void accept(form);
  };

  if (!token || lookupError) {
    return (
      <AuthShell title="Invitation not available" footer={<Link to="/login">Go to sign in</Link>}>
        <p className="muted">
          {lookupError ?? 'This invitation link is incomplete.'} Ask the person who invited you to send a new link.
        </p>
      </AuthShell>
    );
  }
  if (!info || status === 'loading') {
    return (
      <AuthShell title="Opening invitation">
        <LoadingBlock rows={3} label="Loading invitation" />
      </AuthShell>
    );
  }

  const signedInAsInvitee = me && me.user.email === info.email;
  const signedInAsSomeoneElse = me && !signedInAsInvitee && !me.user.is_demo;

  return (
    <AuthShell
      title={`Join ${info.business_name}`}
      subtitle={
        <>
          {info.invited_by ?? 'The owner'} invited <strong>{info.email}</strong> as {ROLE_LABEL[info.role]}.
        </>
      }
    >
      <div className="invite-role">
        <Users size={18} aria-hidden />
        <span>
          <strong>{ROLE_LABEL[info.role]}</strong>: {ROLE_SUMMARY[info.role]}
        </span>
      </div>
      <FormError message={errors.form} />

      {signedInAsInvitee ? (
        <Button variant="primary" className="btn-block" loading={busy} onClick={() => void accept()}>
          Accept and open {info.business_name}
        </Button>
      ) : signedInAsSomeoneElse ? (
        <div className="stack">
          <p className="small">
            You're signed in as <strong>{me.user.email}</strong>, but this invitation is for <strong>{info.email}</strong>.
          </p>
          <Button className="btn-block" onClick={() => void signOut()}>
            Sign out to continue
          </Button>
        </div>
      ) : info.account_exists ? (
        <form className="stack" onSubmit={signInAndAccept} noValidate>
          <p className="small muted" style={{ margin: 0 }}>
            You already have a ChainCast account. Sign in to accept.
          </p>
          <Field label="Email" htmlFor="inv-email">
            <input id="inv-email" className="input" value={info.email} readOnly autoComplete="email" />
          </Field>
          <Field label="Password" htmlFor="inv-login-password" error={errors.fields.password}>
            <PasswordInput
              id="inv-login-password"
              autoComplete="current-password"
              value={loginPassword}
              onChange={(e) => setLoginPassword(e.target.value)}
            />
          </Field>
          <Button type="submit" variant="primary" className="btn-block" loading={busy}>
            Sign in and accept
          </Button>
          <Link className="small" to="/forgot-password">
            Forgot password?
          </Link>
        </form>
      ) : (
        <form className="stack" onSubmit={createAndAccept} noValidate>
          <Field label="Your name" htmlFor="inv-name" error={errors.fields.full_name}>
            <input
              id="inv-name"
              className="input"
              autoComplete="name"
              value={form.full_name}
              onChange={(e) => setForm((f) => ({ ...f, full_name: e.target.value }))}
            />
          </Field>
          <Field label="Choose a password" htmlFor="inv-password" error={errors.fields.password} hint="At least 10 characters">
            <PasswordInput
              id="inv-password"
              autoComplete="new-password"
              value={form.password}
              onChange={(e) => setForm((f) => ({ ...f, password: e.target.value }))}
            />
          </Field>
          <Button type="submit" variant="primary" className="btn-block" loading={busy}>
            Create account and join
          </Button>
        </form>
      )}
    </AuthShell>
  );
}
