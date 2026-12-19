import { AlertTriangle } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { api } from '../api/client';
import type { BusinessInfo, Me, PublicConfig } from '../api/types';
import { ROLE_LABEL, useAuth } from '../auth/AuthContext';
import { FormError, PasswordInput, useFormErrors } from '../components/AuthLayout';
import { Page } from '../components/Layout';
import { useToast } from '../components/Toast';
import { Button, Card, Field, LoadingBlock } from '../components/ui';
import { useApi } from '../lib/useApi';
import { type BusinessForm, BusinessFields, formFromBusiness, validateBusiness } from './Onboarding';

function ProfileCard() {
  const { me, setMe } = useAuth();
  const notify = useToast();
  const errors = useFormErrors();
  const [name, setName] = useState(me?.user.full_name ?? '');
  const [busy, setBusy] = useState(false);
  if (!me) return null;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      errors.setFields({ full_name: 'Enter your name' });
      return;
    }
    errors.clear();
    setBusy(true);
    try {
      setMe(await api.patch<Me>('/api/auth/me', { full_name: name }));
      notify('Profile saved');
    } catch (err) {
      errors.fromError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Your profile">
      <form className="stack" onSubmit={submit} noValidate>
        <FormError message={errors.form} />
        <Field label="Name" htmlFor="pr-name" error={errors.fields.full_name}>
          <input id="pr-name" className="input" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Email" htmlFor="pr-email" hint="Your sign-in email can't be changed here.">
          <input id="pr-email" className="input" value={me.user.is_demo ? 'Demo visitor' : me.user.email} readOnly />
        </Field>
        {me.role && me.business && (
          <p className="small muted" style={{ margin: 0 }}>
            You're {me.role === 'owner' ? 'an' : 'a'} <strong>{ROLE_LABEL[me.role]}</strong> at {me.business.name}.
          </p>
        )}
        <div>
          <Button type="submit" variant="primary" loading={busy} disabled={name.trim() === me.user.full_name}>
            Save profile
          </Button>
        </div>
      </form>
    </Card>
  );
}

function PasswordCard() {
  const notify = useToast();
  const errors = useFormErrors();
  const [form, setForm] = useState({ current: '', next: '', confirm: '' });
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const local: Record<string, string> = {};
    if (!form.current) local.current_password = 'Enter your current password';
    if (form.next.length < 10) local.new_password = 'Use at least 10 characters';
    else if (form.next !== form.confirm) local.confirm = "Passwords don't match";
    if (Object.keys(local).length) {
      errors.setFields(local);
      return;
    }
    errors.clear();
    setBusy(true);
    try {
      await api.post('/api/auth/change-password', { current_password: form.current, new_password: form.next });
      setForm({ current: '', next: '', confirm: '' });
      notify('Password changed. Other devices were signed out.');
    } catch (err) {
      errors.fromError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Password" description="Changing it signs you out everywhere else.">
      <form className="stack" onSubmit={submit} noValidate>
        <FormError message={errors.form} />
        <Field label="Current password" htmlFor="pw-current" error={errors.fields.current_password}>
          <PasswordInput
            id="pw-current"
            autoComplete="current-password"
            value={form.current}
            onChange={(e) => setForm((f) => ({ ...f, current: e.target.value }))}
          />
        </Field>
        <div className="form-grid">
          <Field label="New password" htmlFor="pw-new" error={errors.fields.new_password}>
            <PasswordInput
              id="pw-new"
              autoComplete="new-password"
              value={form.next}
              onChange={(e) => setForm((f) => ({ ...f, next: e.target.value }))}
            />
          </Field>
          <Field label="Repeat new password" htmlFor="pw-confirm" error={errors.fields.confirm}>
            <PasswordInput
              id="pw-confirm"
              autoComplete="new-password"
              value={form.confirm}
              onChange={(e) => setForm((f) => ({ ...f, confirm: e.target.value }))}
            />
          </Field>
        </div>
        <div>
          <Button type="submit" variant="primary" loading={busy}>
            Change password
          </Button>
        </div>
      </form>
    </Card>
  );
}

function BusinessCard({ business, config }: { business: BusinessInfo; config: PublicConfig }) {
  const { refresh } = useAuth();
  const notify = useToast();
  const errors = useFormErrors();
  const [form, setForm] = useState<BusinessForm>(formFromBusiness(business));
  const [busy, setBusy] = useState(false);
  useEffect(() => setForm(formFromBusiness(business)), [business]);

  const currencyChanged = form.currency !== business.currency.code;
  const dirty = JSON.stringify(form) !== JSON.stringify(formFromBusiness(business));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const local = validateBusiness(form);
    if (Object.keys(local).length) {
      errors.setFields(local);
      return;
    }
    errors.clear();
    setBusy(true);
    try {
      await api.put('/api/business', form);
      await refresh();
      notify('Business settings saved');
    } catch (err) {
      errors.fromError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Business" description="Shown to everyone on your team.">
      <form className="stack" onSubmit={submit} noValidate>
        <FormError message={errors.form} />
        <BusinessFields form={form} onChange={setForm} errors={errors.fields} config={config} idPrefix="bs" />
        {currencyChanged && (
          <div className="alert alert-warning" role="status">
            <AlertTriangle size={16} />
            <span>
              Amounts are not converted. Existing prices and costs keep their numbers and will be shown in {form.currency}.
            </span>
          </div>
        )}
        <div>
          <Button type="submit" variant="primary" loading={busy} disabled={!dirty}>
            Save business settings
          </Button>
        </div>
      </form>
    </Card>
  );
}

function BusinessSummary({ business }: { business: BusinessInfo }) {
  return (
    <Card title="Business">
      <dl className="dl">
        <div>
          <dt>Name</dt>
          <dd>{business.name}</dd>
        </div>
        <div>
          <dt>Industry</dt>
          <dd>{business.industry}</dd>
        </div>
        <div>
          <dt>Country</dt>
          <dd>{business.country_name}</dd>
        </div>
        <div>
          <dt>Currency</dt>
          <dd>
            {business.currency.code} · {business.currency.name}
          </dd>
        </div>
      </dl>
      <p className="xs muted" style={{ marginBottom: 0 }}>
        Only owners can change these.
      </p>
    </Card>
  );
}

export function SettingsPage() {
  const { me, can } = useAuth();
  const config = useApi<PublicConfig>('/api/auth/config');
  if (!me?.business) return null;
  return (
    <Page title="Settings">
      <div className="settings-grid">
        <div className="stack">
          <ProfileCard />
          {!me.user.is_demo && <PasswordCard />}
        </div>
        <div className="stack">
          {can('manage_business') ? (
            config.data ? (
              <BusinessCard business={me.business} config={config.data} />
            ) : (
              <Card title="Business">
                <LoadingBlock rows={4} />
              </Card>
            )
          ) : (
            <BusinessSummary business={me.business} />
          )}
        </div>
      </div>
    </Page>
  );
}
