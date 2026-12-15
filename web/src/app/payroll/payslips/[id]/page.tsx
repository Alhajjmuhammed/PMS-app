'use client';

/** One employee's payslip, for those who prepare the payroll. */
import { useParams } from 'next/navigation';
import PayslipScreen from '@/components/payroll/PayslipScreen';
import { PAYROLL } from '@/lib/payroll';

export default function PayslipPage() {
  const { id } = useParams<{ id: string }>();
  return <PayslipScreen base={`${PAYROLL}payslips/${id}/`} back={(doc) => (doc ? `/payroll/runs/${doc.run}` : '/payroll')} />;
}
