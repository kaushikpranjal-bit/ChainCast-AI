import { Check, Copy, Info, MailPlus, UserCheck, UserX } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { ApiError, api } from '../api/client';
import type { PendingInvitation, Role, Team, TeamMember } from '../api/types';
import { ROLE_LABEL, useAuth } from '../auth/AuthContext';
import { FormError, useFormErrors } from '../components/AuthLayout';
import { ConfirmDialog, Dialog } from '../components/Dialog';
import { Page } from '../components/Layout';
import { useToast } from '../components/Toast';
import { Badge, Button, Card, EmptyState, ErrorState, Field, LoadingBlock } from '../components/ui';
import { date } from '../lib/format';
import { useApi } from '../lib/useApi';

const ROLES: Role[] = ['owner', 'manager', 'staff'];
const ROLE_HELP: Record<Role, string> = {
  owner: 'Everything, including team members and business settings',
  manager: 'Products, suppliers, purchase orders, reports and imports',
  staff: 'Record sales, count stock and receive deliveries',
};

function InviteCard({ onInvited, demo }: { onInvited: () => void; demo: boolean }) {
  const errors = useFormErrors();
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<Role>('staff');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ url: string; email: string; sent: boolean } | null>(null);
  const [copied, setCopied] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) {
      errors.setFields({ email: 'Enter a valid email address' });
      return;
    }
    errors.clear();
    setBusy(true);
    try {
      const res = await api.post<{ invite_url: string; email_sent: boolean; invitation: PendingInvitation }>(
        '/api/team/invitations',
        { email, role },
      );
      setResult({ url: res.invite_url, email: res.invitation.email, sent: res.email_sent });
      setEmail('');
      onInvited();
    } catch (err) {
      errors.fromError(err);
    } finally {
      setBusy(false);
    }
  };

  const copy = async () => {
    if (!result) return;
    try {
      await navigator.clipboard.writeText(result.url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  if (demo) {
    return (
      <Card title="Invite someone">
        <p className="small muted" style={{ margin: 0 }}>
          Invitations are turned off in the sample workspace. Create a free account to build your own team.
        </p>
      </Card>
    );
  }

  return (
    <Card title="Invite someone" description="They get a link to join. Links work once and expire after 7 days.">
      <form className="stack" onSubmit={submit} noValidate>
        <FormError message={errors.form} />
        <Field label="Email" htmlFor="inv-email" error={errors.fields.email}>
          <input
            id="inv-email"
            className="input"
            type="email"
            inputMode="email"
            autoComplete="off"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </Field>
        <fieldset className="role-picker">
          <legend className="label">Role</legend>
          {ROLES.map((r) => (
            <label key={r} className={`role-option ${role === r ? 'selected' : ''}`}>
              <input type="radio" name="invite-role" value={r} checked={role === r} onChange={() => setRole(r)} />
              <span>
                <strong>{ROLE_LABEL[r]}</strong>
                <span className="xs muted">{ROLE_HELP[r]}</span>
              </span>
            </label>
          ))}
        </fieldset>
        <div>
          <Button type="submit" variant="primary" icon={<MailPlus size={16} />} loading={busy}>
            Create invitation
          </Button>
        </div>
      </form>
      <Dialog
        open={!!result}
        onClose={() => setResult(null)}
        title="Invitation ready"
        size="sm"
        footer={
          <Button variant="primary" onClick={() => setResult(null)}>
            Done
          </Button>
        }
      >
        {result && (
          <div className="stack">
            <p className="small" style={{ margin: 0 }}>
              {result.sent
                ? `We emailed ${result.email} a link. You can also share it yourself:`
                : `Send this link to ${result.email} by WhatsApp, SMS or email. It's shown only once.`}
            </p>
            <div className="copy-field">
              <input
                className="input mono"
                value={result.url}
                readOnly
                aria-label="Invitation link"
                onFocus={(e) => e.target.select()}
              />
              <Button icon={copied ? <Check size={16} /> : <Copy size={16} />} onClick={() => void copy()}>
                {copied ? 'Copied' : 'Copy'}
              </Button>
            </div>
          </div>
        )}
      </Dialog>
    </Card>
  );
}

function MemberRow({ member, onChanged }: { member: TeamMember; onChanged: () => void }) {
  const notify = useToast();
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);

  const update = async (body: { role?: Role; is_active?: boolean }, message: string) => {
    setBusy(true);
    try {
      await api.patch(`/api/team/members/${member.id}`, body);
      notify(message);
      onChanged();
    } catch (err) {
      notify(err instanceof ApiError ? err.message : 'Could not update this team member', 'error');
    } finally {
      setBusy(false);
      setConfirm(false);
    }
  };

  return (
    <li className={`member ${member.is_active ? '' : 'member-inactive'}`}>
      <div className="member-who">
        <span className="avatar" aria-hidden>
          {member.full_name.slice(0, 1).toUpperCase()}
        </span>
        <span className="grow" style={{ minWidth: 0 }}>
          <strong className="truncate">
            {member.full_name} {member.is_you && <Badge tone="info">You</Badge>}
          </strong>
          <span className="xs muted truncate">{member.email}</span>
        </span>
      </div>
      <div className="member-actions">
        {member.is_you ? (
          <span className="small">{ROLE_LABEL[member.role]}</span>
        ) : (
          <>
            {member.is_active ? (
              <select
                className="select"
                aria-label={`Role for ${member.full_name}`}
                value={member.role}
                disabled={busy}
                onChange={(e) =>
                  void update(
                    { role: e.target.value as Role },
                    `${member.full_name} is now ${ROLE_LABEL[e.target.value as Role]}`,
                  )
                }
              >
                {ROLES.map((r) => (
                  <option key={r} value={r}>
                    {ROLE_LABEL[r]}
                  </option>
                ))}
              </select>
            ) : (
              <Badge tone="neutral">Deactivated</Badge>
            )}
            {member.is_active ? (
              <Button variant="ghost" size="sm" icon={<UserX size={15} />} onClick={() => setConfirm(true)} disabled={busy}>
                Deactivate
              </Button>
            ) : (
              <Button
                size="sm"
                icon={<UserCheck size={15} />}
                loading={busy}
                onClick={() => void update({ is_active: true }, `${member.full_name} can sign in to this business again`)}
              >
                Reactivate
              </Button>
            )}
          </>
        )}
      </div>
      <ConfirmDialog
        open={confirm}
        title={`Deactivate ${member.full_name}?`}
        message="They lose access to this business straight away. Their past sales and stock changes stay in your records. You can reactivate them later."
        confirmLabel="Deactivate"
        danger
        busy={busy}
        onConfirm={() => void update({ is_active: false }, `${member.full_name} no longer has access`)}
        onCancel={() => setConfirm(false)}
      />
    </li>
  );
}

function InvitationRow({ invitation, onChanged }: { invitation: PendingInvitation; onChanged: () => void }) {
  const notify = useToast();
  const [busy, setBusy] = useState(false);
  const revoke = async () => {
    setBusy(true);
    try {
      await api.del(`/api/team/invitations/${invitation.id}`);
      notify('Invitation cancelled');
      onChanged();
    } catch (err) {
      notify(err instanceof ApiError ? err.message : 'Could not cancel the invitation', 'error');
      setBusy(false);
    }
  };
  return (
    <li className="member">
      <div className="member-who">
        <span className="avatar avatar-pending" aria-hidden>
          <MailPlus size={15} />
        </span>
        <span className="grow" style={{ minWidth: 0 }}>
          <strong className="truncate">{invitation.email}</strong>
          <span className="xs muted">
            {ROLE_LABEL[invitation.role]} · expires {date(invitation.expires_at)}
          </span>
        </span>
      </div>
      <div className="member-actions">
        <Button variant="ghost" size="sm" loading={busy} onClick={() => void revoke()}>
          Cancel invite
        </Button>
      </div>
    </li>
  );
}

export function TeamPage() {
  const { me } = useAuth();
  const team = useApi<Team>('/api/team');
  const active = team.data?.members.filter((m) => m.is_active).length ?? 0;
  return (
    <Page title="Team" subtitle={team.data ? `${active} active member${active === 1 ? '' : 's'}` : undefined}>
      <div className="settings-grid">
        <div className="stack">
          <Card title="Members" flush>
            {team.loading ? (
              <div className="card-body">
                <LoadingBlock rows={3} />
              </div>
            ) : team.error ? (
              <div className="card-body">
                <ErrorState error={team.error} onRetry={team.reload} />
              </div>
            ) : (
              <ul className={`member-list ${team.refreshing ? 'refreshing' : ''}`}>
                {team.data?.members.map((m) => (
                  <MemberRow key={m.id} member={m} onChanged={team.reload} />
                ))}
              </ul>
            )}
          </Card>
          {team.data && (
            <Card title="Pending invitations" flush>
              {team.data.invitations.length ? (
                <ul className="member-list">
                  {team.data.invitations.map((i) => (
                    <InvitationRow key={i.id} invitation={i} onChanged={team.reload} />
                  ))}
                </ul>
              ) : (
                <EmptyState title="No pending invitations">Invite people below; they'll appear here until they join.</EmptyState>
              )}
            </Card>
          )}
        </div>
        <div className="stack">
          <InviteCard onInvited={team.reload} demo={!!me?.business?.is_demo} />
          <div className="alert alert-info">
            <Info size={16} />
            <span className="small">
              Deactivated people can't open this business, but everything they recorded is kept. A business always keeps at least
              one owner.
            </span>
          </div>
        </div>
      </div>
    </Page>
  );
}
