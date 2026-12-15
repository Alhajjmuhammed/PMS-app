'use client';

/** One of the signed-in person's own payslips. */
import { useParams } from 'next/navigation';
import PayslipScreen from '@/components/payroll/PayslipScreen';
import { PAYROLL } from '@/lib/payroll';

export default function MyPayslipPage() {
  const { id } = useParams<{ id: string }>();
  return <PayslipScreen base={`${PAYROLL}my-payslips/${id}/`} back={() => '/my-payslips'} />;
}
