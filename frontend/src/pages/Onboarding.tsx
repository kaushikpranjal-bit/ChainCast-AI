import { Building2, LogOut } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import type { BusinessInfo, Me, PublicConfig } from '../api/types';
import { ROLE_LABEL, useAuth } from '../auth/AuthContext';
import { AuthShell, FormError, useFormErrors } from '../components/AuthLayout';
import { Button, Field, LoadingBlock } from '../components/ui';
import { useApi } from '../lib/useApi';

export interface BusinessForm {
  name: string;
  industry: string;
  country: string;
  currency: string;
}

export function validateBusiness(form: BusinessForm): Record<string, string> {
  const errors: Record<string, string> = {};
  if (form.name.trim().length < 2) errors.name = 'Enter your business name';
  if (!form.industry) errors.industry = 'Choose what your business does';
  if (!form.country) errors.country = 'Choose a country';
  if (!form.currency) errors.currency = 'Choose a currency';
  return errors;
}

/** Name, industry, country and currency. Shared by onboarding and business settings. */
export function BusinessFields({
  form,
  onChange,
  errors,
  config,
  idPrefix,
}: {
  form: BusinessForm;
  onChange: (next: BusinessForm) => void;
  errors: Record<string, string>;
  config: PublicConfig;
  idPrefix: string;
}) {
  const featured = config.currencies.filter((c) => c.featured);
  const others = config.currencies.filter((c) => !c.featured);
  const pickCountry = (code: string) => {
    const country = config.countries.find((c) => c.code === code);
    // Suggest the country's currency; people can still choose another.
    const currency = country && config.currencies.some((c) => c.code === country.currency) ? country.currency : form.currency;
    onChange({ ...form, country: code, currency });
  };
  return (
    <>
      <Field label="Business name" htmlFor={`${idPrefix}-name`} error={errors.name}>
        <input
          id={`${idPrefix}-name`}
          className="input"
          autoComplete="organization"
          value={form.name}
          onChange={(e) => onChange({ ...form, name: e.target.value })}
        />
      </Field>
      <Field label="What does your business do?" htmlFor={`${idPrefix}-industry`} error={errors.industry}>
        <select
          id={`${idPrefix}-industry`}
          className="select"
          value={form.industry}
          onChange={(e) => onChange({ ...form, industry: e.target.value })}
        >
          <option value="">Choose one</option>
          {config.industries.map((i) => (
            <option key={i} value={i}>
              {i}
            </option>
          ))}
        </select>
      </Field>
      <div className="form-grid">
        <Field label="Country" htmlFor={`${idPrefix}-country`} error={errors.country}>
          <select
            id={`${idPrefix}-country`}
            className="select"
            value={form.country}
            onChange={(e) => pickCountry(e.target.value)}
          >
            <option value="">Choose a country</option>
            {config.countries.map((c) => (
              <option key={c.code} value={c.code}>
                {c.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Currency" htmlFor={`${idPrefix}-currency`} error={errors.currency}>
          <select
            id={`${idPrefix}-currency`}
            className="select"
            value={form.currency}
            onChange={(e) => onChange({ ...form, currency: e.target.value })}
          >
            <option value="">Choose a currency</option>
            <optgroup label="Common">
              {featured.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.code} · {c.name}
                </option>
              ))}
            </optgroup>
            <optgroup label="All currencies">
              {others.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.code} · {c.name}
                </option>
              ))}
            </optgroup>
          </select>
        </Field>
      </div>
    </>
  );
}

export function formFromBusiness(b: BusinessInfo): BusinessForm {
  return { name: b.name, industry: b.industry, country: b.country, currency: b.currency.code };
}

export function OnboardingPage() {
  const { me, setMe, signOut } = useAuth();
  const navigate = useNavigate();
  const config = useApi<PublicConfig>('/api/auth/config');
  const errors = useFormErrors();
  const [form, setForm] = useState<BusinessForm>({ name: '', industry: '', country: '', currency: '' });
  const [busy, setBusy] = useState(false);
  const [switching, setSwitching] = useState<number | null>(null);
  const expiredDemo = !!me && me.user.is_demo && !me.business;

  useEffect(() => {
    // A demo that expired has nothing left to open: start over from the sign-in screen.
    if (expiredDemo) void signOut();
  }, [expiredDemo, signOut]);

  if (!me || expiredDemo) return null;
  if (me.business) return <Navigate to="/" replace />;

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
      setMe(await api.post<Me>('/api/businesses', form));
      navigate('/', { replace: true });
    } catch (err) {
      errors.fromError(err);
      setBusy(false);
    }
  };

  const switchTo = async (id: number) => {
    setSwitching(id);
    try {
      setMe(await api.post<Me>('/api/auth/switch', { business_id: id }));
      navigate('/', { replace: true });
    } catch (err) {
      errors.fromError(err);
      setSwitching(null);
    }
  };

  const firstName = me.user.full_name.split(' ')[0];
  return (
    <AuthShell
      wide
      title={me.memberships.length ? 'Choose a business' : `Welcome, ${firstName}`}
      subtitle={
        me.memberships.length
          ? 'Open one of your businesses, or set up a new one below.'
          : 'Tell us about your business. You can change this later in Settings.'
      }
      footer={
        <button type="button" className="link-button" onClick={() => void signOut()}>
          <LogOut size={14} /> Sign out ({me.user.email})
        </button>
      }
    >
      {me.memberships.length > 0 && (
        <ul className="business-list">
          {me.memberships.map((m) => (
            <li key={m.business_id}>
              <button type="button" onClick={() => void switchTo(m.business_id)} disabled={switching !== null}>
                <Building2 size={18} aria-hidden />
                <span className="grow">
                  <strong>{m.business_name}</strong>
                  <span className="xs muted">{ROLE_LABEL[m.role]}</span>
                </span>
                {switching === m.business_id && <span className="spinner" aria-hidden />}
              </button>
            </li>
          ))}
        </ul>
      )}
      {config.loading ? (
        <LoadingBlock rows={4} label="Loading" />
      ) : config.data ? (
        <form className="stack" onSubmit={submit} noValidate>
          {me.memberships.length > 0 && <h2 className="auth-section">Set up a new business</h2>}
          <FormError message={errors.form} />
          <BusinessFields form={form} onChange={setForm} errors={errors.fields} config={config.data} idPrefix="ob" />
          <Button type="submit" variant="primary" className="btn-block" loading={busy}>
            Create business
          </Button>
        </form>
      ) : (
        <FormError message="Could not load the setup options. Refresh the page to try again." />
      )}
    </AuthShell>
  );
}
