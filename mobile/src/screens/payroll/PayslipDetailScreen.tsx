import React from 'react';
import { View, StyleSheet, ScrollView } from 'react-native';
import { Card, Text } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { payrollApi } from '../../services/apiServices';
import { ErrorMessage, Loading } from '../../components';
import { PrintDocument } from '../../components/PrintDocument';
import { displayDate } from '../../utils/dates';
import { money } from '../../utils/format';
import { t } from '../../i18n';
import { C } from '../../theme';

/** One own payslip: the same document as the web page and the PDF. */
export default function PayslipDetailScreen({ route }: any) {
  const { id } = route.params;
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['my-payslips', id],
    queryFn: async () => (await payrollApi.mySlip(id)).data,
  });

  if (isLoading) return <Loading message={t('Loading your payslips...')} />;
  if (error || !data) return <ErrorMessage error={error} message={t('Your payslips could not be loaded.')} onRetry={refetch} />;

  const doc = data;
  const row = (label: string, value: string, note = '', bold = false) => (
    <View key={label + note} style={styles.row}>
      <View style={styles.label}>
        <Text variant="bodyMedium" style={bold && styles.bold}>{label}</Text>
        {!!note && <Text variant="bodySmall" style={styles.muted}>{note}</Text>}
      </View>
      <Text variant="bodyMedium" style={[styles.value, bold && styles.bold]}>{value}</Text>
    </View>
  );
  const amount = (value: string) => money(value, doc.currency);
  // (the hotel's own names of an allowance or deduction stay as typed)
  const lines = (list: any[]) => list.map((x, i) => (
    <React.Fragment key={i}>
      {row([x.label && t(x.label), x.name].filter(Boolean).join(' · '), amount(x.amount), x.note ? t(x.note, x.values) : '')}
    </React.Fragment>
  ));

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content}>
      <Card style={styles.band}>
        <Card.Content>
          <Text variant="titleMedium" style={styles.white}>{`${t(doc.month)} ${doc.year}`}</Text>
          <Text variant="bodyMedium" style={styles.light}>{t('Net pay')}</Text>
          <Text variant="headlineMedium" style={styles.white}>{amount(doc.net)}</Text>
          {!!doc.paid_on && <Text variant="bodyMedium" style={styles.light}>{t('Paid on {date}', { date: displayDate(doc.paid_on) })}</Text>}
        </Card.Content>
      </Card>

      {doc.agreed?.length > 0 && (
        <Card>
          <Card.Title title={t('Agreed in another currency')} titleNumberOfLines={2} />
          <Card.Content>
            {doc.agreed.map((x: any, i: number) => (
              <React.Fragment key={i}>
                {row([x.label && t(x.label), x.name, x.per && t(x.per)].filter(Boolean).join(' · '),
                  `${money(x.amount, x.currency)}\n= ${amount(x.shillings)}`, x.note ? t(x.note, x.values) : '')}
              </React.Fragment>
            ))}
            {row(t('Exchange rate:'), (doc.rates ?? []).join('\n'))}
          </Card.Content>
        </Card>
      )}

      <Card>
        <Card.Title title={t('Earnings')} />
        <Card.Content>
          {lines(doc.earnings)}
          {row(t('Gross pay'), amount(doc.gross), '', true)}
        </Card.Content>
      </Card>

      <Card>
        <Card.Title title={t('Deductions')} />
        <Card.Content>
          {lines(doc.deductions)}
          {row(t('Total deductions'), amount(doc.total_deductions), '', true)}
          {row(t('Taxable pay'), amount(doc.taxable))}
        </Card.Content>
      </Card>

      {doc.employer.length > 0 && (
        <Card>
          <Card.Title title={t('Paid by the employer')} subtitle={t('Not taken from the pay.')} />
          <Card.Content>{lines(doc.employer)}</Card.Content>
        </Card>
      )}

      <Card>
        <Card.Title title={t('Details')} />
        <Card.Content>
          {([
            [t('Employee'), doc.employee.name], [t('Staff no.:'), doc.employee.number], [t('Job:'), doc.employee.job_title],
            [t('Department:'), doc.employee.department], [t(doc.labels?.tin ?? 'TIN:'), doc.employee.tin], [t(doc.labels?.pension ?? 'NSSF no.:'), doc.employee.nssf_number],
            [t(doc.labels?.student_loan ?? 'HESLB no.:'), doc.employee.student_loan_number],
            [t('Paid by:'), [doc.pay_method && t(doc.pay_method), doc.account].filter(Boolean).join(' · ')], [t('Reference:'), doc.reference],
          ] as [string, string][]).filter(([, value]) => value).map(([label, value]) => row(label, value))}
        </Card.Content>
      </Card>

      <Card>
        <Card.Content>
          <PrintDocument load={(lang) => payrollApi.mySlipPdf(id, lang)} />
        </Card.Content>
      </Card>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: C.page },
  content: { padding: 16, gap: 12 },
  band: { backgroundColor: C.brand800 },
  white: { color: C.white, fontWeight: 'bold' },
  light: { color: C.brand200 },
  row: { flexDirection: 'row', justifyContent: 'space-between', gap: 12, paddingVertical: 6 },
  label: { flex: 1 },
  value: { flexShrink: 1, textAlign: 'right' },
  bold: { fontWeight: 'bold' },
  muted: { color: C.muted },
});
