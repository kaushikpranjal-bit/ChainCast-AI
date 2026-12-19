import { AlertCircle, Eye, EyeOff } from 'lucide-react';
import { type InputHTMLAttributes, type ReactNode, useEffect, useState } from 'react';
import { ApiError } from '../api/client';

export function BrandMark({ size = 32 }: { size?: number }) {
  return (
    <svg className="brand-mark" width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <rect width="32" height="32" rx="7" fill="#0f5f58" />
      <path d="M8 21l5-6 4 3 7-9" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="24" cy="9" r="2.2" fill="#fff" />
    </svg>
  );
}

/** Centered single-column layout for sign-in, sign-up and onboarding screens. */
export function AuthShell({
  title,
  subtitle,
  children,
  footer,
  wide,
}: {
  title: string;
  subtitle?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    document.title = `${title} · ChainCast AI`;
  }, [title]);
  return (
    <div className="auth-page">
      <main id="main" className={`auth-card ${wide ? 'auth-card-wide' : ''}`}>
        <div className="auth-brand">
          <BrandMark />
          <span>ChainCast AI</span>
        </div>
        <h1>{title}</h1>
        {subtitle && <p className="auth-subtitle">{subtitle}</p>}
        {children}
      </main>
      {footer && <div className="auth-footer">{footer}</div>}
    </div>
  );
}

export function PasswordInput(props: InputHTMLAttributes<HTMLInputElement>) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="password-input">
      <input {...props} className="input" type={visible ? 'text' : 'password'} />
      <button
        type="button"
        className="password-toggle"
        onClick={() => setVisible((v) => !v)}
        aria-label={visible ? 'Hide password' : 'Show password'}
        aria-pressed={visible}
      >
        {visible ? <EyeOff size={17} /> : <Eye size={17} />}
      </button>
    </div>
  );
}

export function FormError({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="alert alert-error" role="alert">
      <AlertCircle size={16} />
      <span>{message}</span>
    </div>
  );
}

/** Splits an API failure into per-field messages and one message for the whole form. */
export function useFormErrors() {
  const [fields, setFields] = useState<Record<string, string>>({});
  const [form, setForm] = useState<string | null>(null);
  return {
    fields,
    form,
    clear: () => {
      setFields({});
      setForm(null);
    },
    setFields,
    setForm,
    fromError: (err: unknown) => {
      if (err instanceof ApiError) {
        if (Object.keys(err.fieldErrors).length) {
          setFields(err.fieldErrors);
          setForm(null);
        } else {
          setFields({});
          setForm(err.message);
        }
      } else {
        setForm('Something went wrong. Please try again.');
      }
    },
  };
}

/** Reads `#token=…` from the URL fragment. Fragments never reach the server or its logs. */
export function tokenFromHash(): string {
  const match = /(?:^|[#&])token=([\w-]+)/.exec(window.location.hash);
  return match ? match[1] : '';
}
