/** Payroll: what the server sends (backend/api/v1/payroll) and a few words for it. */
import { msg, t } from './i18n';

export const PAYROLL = '/api/v1/payroll/';

export type Basis = 'MONTHLY' | 'DAILY' | 'HOURLY';
export type RunStatus = 'DRAFT' | 'CALCULATED' | 'APPROVED' | 'PAID';

export interface Salary { id: number; basis: Basis; amount: string; currency: string; valid_from: string; reason: string; by_name: string; at: string }
export interface PayItem {
  id: number; employee: number; kind: 'EARNING' | 'DEDUCTION' | 'ADJUSTMENT'; name: string; amount: string; currency: string;
  taxable: boolean; pensionable: boolean; first_month: string; last_month: string | null; reason: string; by_name: string;
}
export interface Advance {
  id: number; employee: number; name: string; amount: string; instalment: string; given_on: string; first_month: string;
  balance: string; repayments: { amount: string; month: string; note: string; by_name: string; at: string }[]; by_name: string;
}
export interface Employee {
  id: number; number: string; name: string; job_title: string; department: number | null; department_name: string;
  user: number | null; user_email: string; contract: string; start_date: string; end_date: string | null; pay_method: string;
  bank_name: string; bank_account: string; mobile_number: string; tin: string; nssf_number: string; in_pension: boolean;
  student_loan: boolean; student_loan_number: string; is_resident: boolean; secondary_employment: boolean;
  is_active: boolean; salary: Salary | null;
}
export interface EmployeeFile extends Employee { salaries: Salary[]; items: PayItem[]; loans: Advance[] }

export const FIGURES = [
  'gross', 'taxable', 'paye', 'pension_employee', 'student_loan', 'advances', 'other_deductions', 'total_deductions', 'net',
  'pension_employer', 'sdl', 'wcf', 'health_employee', 'health_employer',
] as const;
export type Figures = Record<(typeof FIGURES)[number], string>;

export interface Run {
  id: number; month: string; status: RunStatus; currency: string; sdl_applies: boolean; totals: Partial<Figures>;
  /** Where the hotel was when it was calculated: its words (NSSF or ZSSF). */
  place?: string;
  calculated_by_name: string; calculated_at: string | null; approved_by_name: string; approved_at: string | null;
  paid_by_name: string; paid_at: string | null; paid_on: string | null; paid_method: string; paid_reference: string;
}
export interface Warning { level: 'stop' | 'check'; text: string; values: Record<string, string> }
export interface Slip extends Figures { id: number; employee: number; name: string; number: string; department: string; warnings: Warning[] }
export interface RunInput {
  employee: number; units: string | null; overtime_hours: string; overtime_multiplier: string | null; absent_days: string;
  service_charge: string;
}
/** Another currency something in the run is agreed in, and the rate of this month once it is typed. */
export interface RunCurrency {
  currency: string; unit: string; rate: string | null; text: string | null; by_name: string | null; at: string | null;
  /** What the hotel last wrote down; only offered. `pay_run`: the month it was used for, '' for the rate for guests. */
  suggestion: { rate: string; unit: string; text: string; at: string; pay_run: string } | null;
}
export interface RunFile extends Run {
  exchange?: RunCurrency[]; hotel_currency?: string;
  outdated: boolean; blockers: string[]; may_reopen: boolean;
  people: { employee: number; name: string; number: string; basis: Basis }[];
  inputs: RunInput[]; slips: Slip[]; events: { action: string; reason: string; by_name: string; at: string }[];
}
export interface Payment {
  number: string; name: string; method: string; bank_name: string; account: string; amount: string; currency: string;
}

export interface Rates {
  id: number | null; valid_from: string; bands: { over: string; rate: string }[]; nonresident_rate: string;
  nonresident_after_pension: boolean; secondary_rate: string; pension_employee_rate: string; pension_employer_rate: string;
  sdl_rate: string; sdl_min_employees: number; wcf_rate: string; wcf_fixed_only: boolean; student_loan_rate: string;
  pension_base?: 'GROSS' | 'BASIC'; health_on?: boolean; health_employee_rate?: string; health_employer_rate?: string;
  /** The place they were entered for. */
  place?: string;
  note: string; created_by_name: string; created_at: string | null; confirmed_by_name: string; confirmed_at: string | null;
}
export interface PayrollSettings {
  working_days: string; working_hours: string; overtime_multiplier: string; minimum_wage: string | null; sdl: string;
}

export const MONTHS = [   // (their Swahili names are those of the payslip)
  'January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December',
];

/** "2026-11-01" -> "November 2026" */
export const monthName = (value: string): string => `${t(MONTHS[Number(value.slice(5, 7)) - 1] ?? '')} ${value.slice(0, 4)}`;

/** "7.50" -> "7.5", for a rate or a number of hours. */
export const plain = (value: string | number | null | undefined): string =>
  (value === null || value === undefined || value === '' ? '' : String(Number(value)));

/** A warning of a payslip; "what" is a list of missing things: "NSSF number, bank account". */
export const warning = (w: Warning): string => t(w.text, {
  ...w.values, ...(w.values.what && { what: w.values.what.split(', ').map((x) => t(x)).join(', ') }),
});

export const PER: Record<Basis, string> = { MONTHLY: msg('per month'), DAILY: msg('per day'), HOURLY: msg('per hour') };

/** Days or hours worked, typed as text: "" for nothing. */
export const sumOf = (values: (string | undefined)[]): number => values.reduce((a, b) => a + Number(b || 0), 0);
