import React, { useEffect, useRef, useState } from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Card, Text, Button, TextInput, RadioButton, HelperText } from 'react-native-paper';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { billingApi } from '../../services/apiServices';
import { useNavigation, useRoute } from '@react-navigation/native';
import { ErrorMessage, Loading } from '../../components';
import { hasDecimals, money, propertyCurrency, toNumber } from '../../utils/format';
import {
  followRate, inSecondCurrency, MOBILE_MONEY_METHODS, paymentBody, paymentFormError, paysOfBill, referenceLabel,
  type PaymentForm, type SecondCurrency,
} from '../../utils/payments';
import { forgetRecordedKey, isDefiniteAnswer, NO_ANSWER_TEXT, sendOnce } from '../../utils/requestKey';
import { C } from '../../theme';
import { t } from '../../i18n';

/** 40570, not 40570.00, for a currency without cents. */
const plain = (value: string | number) => (hasDecimals(propertyCurrency()) ? Number(value).toFixed(2) : String(Number(value)));

/** Record a payment on a folio (from check-out) or on an invoice of it. */
export default function PaymentScreen() {
  const navigation = useNavigation();
  const route = useRoute<any>();
  const queryClient = useQueryClient();
  const { invoiceId, folioId } = route.params ?? {};
  const balance = Number(route.params?.balance);
  const scope = `pay.${folioId}`;

  const [method, setMethod] = useState('CASH');
  const [amount, setAmount] = useState(Number.isFinite(balance) && balance > 0 ? plain(balance) : '');
  const [reference, setReference] = useState('');
  const [companyAccount, setCompanyAccount] = useState<number | null>(null);
  const [currency, setCurrency] = useState('');
  const [rateId, setRateId] = useState<number | null>(null);
  const sending = useRef(false);
  const form: PaymentForm = { amount, method, reference, companyAccount, currency, rateId };

  // Which methods can pay this folio, the companies that may owe, the guest's points
  const optionsQuery = useQuery({
    queryKey: ['paymentOptions', folioId],
    queryFn: async () => (await billingApi.paymentOptions(folioId)).data,
    enabled: !!folioId,
  });
  const options = optionsQuery.data;
  const second: SecondCurrency | null = options?.second_currency ?? null;
  const inSecond = !!second && currency === second.currency;
  const due: string = options?.amount_due ?? options?.balance ?? '0';

  // The rate was changed (or switched off) while the form was open
  const shown = useRef(second);
  useEffect(() => {
    if (!options) return;
    const patch = followRate(form, shown.current, second);
    shown.current = second;
    if (!patch) return;
    if (patch.currency !== undefined) setCurrency(patch.currency);
    if (patch.rateId !== undefined) setRateId(patch.rateId);
    if (patch.amount !== undefined) setAmount(patch.amount);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [options]);

  const chooseCurrency = (value: string) => {
    setCurrency(value);
    setRateId(value && second ? second.rate_id : null);
    setAmount(value && second ? (Number(second.balance) > 0 ? String(second.balance) : '')
      : toNumber(due) > 0 ? plain(due) : '');
  };

  // Once, when the screen opens: an earlier try may have been recorded although its answer got lost
  useEffect(() => {
    if (!folioId) return;
    billingApi.folios.get(folioId)
      .then((r: any) => forgetRecordedKey(scope, r.data?.payments))
      .catch(() => undefined);
  }, [folioId, scope]);

  const paymentMutation = useMutation({
    mutationFn: () =>
      sendOnce(scope, (key) => {
        const body = { ...paymentBody(form), idempotency_key: key };
        return invoiceId ? billingApi.recordPayment(invoiceId, body) : billingApi.payments.create(folioId, body);
      }),
    onSuccess: (resp: any) => {
      queryClient.invalidateQueries({ queryKey: ['invoice', invoiceId] });
      queryClient.invalidateQueries({ queryKey: ['invoices'] });
      queryClient.invalidateQueries({ queryKey: ['folio'] });
      queryClient.invalidateQueries({ queryKey: ['paymentOptions'] });
      Alert.alert(t('Success'), resp?.data?.replayed ? t('This payment was already recorded.') : t('Payment recorded successfully!'), [
        { text: 'OK', onPress: () => navigation.goBack() },
      ]);
    },
    onError: (error: any) => {
      if (error?.statusCode === 409) optionsQuery.refetch();   // another rate: show the new amount
      Alert.alert(t('Error'), isDefiniteAnswer(error) ? error?.message || t('Failed to record payment') : t(NO_ANSWER_TEXT));
    },
    onSettled: () => { sending.current = false; },
  });

  const handleSubmit = () => {
    const problem = paymentFormError(form);
    if (problem) {
      Alert.alert(t('Error'), problem);
      return;
    }
    if (sending.current) return;   // a second tap before the button is disabled
    sending.current = true;
    paymentMutation.mutate();
  };

  if (!folioId) return <ErrorMessage message={t('No folio selected')} />;
  if (optionsQuery.isLoading) return <Loading message={t('Loading payment methods...')} />;
  if (!options) {
    return <ErrorMessage error={optionsQuery.error} message={t('Failed to load the payment methods')} onRetry={optionsQuery.refetch} />;
  }

  const methods: any[] = (options.methods || []).filter((m: any) => m.available);
  const chooseMethod = (value: string) => {
    setMethod(value);
    setReference('');
    if (currency && !methods.find((m) => m.value === value)?.second_currency) chooseCurrency('');
  };

  return (
    <ScrollView style={styles.container} keyboardShouldPersistTaps="handled">
      <Card style={styles.card}>
        <Card.Content>
          <Text variant="titleLarge" style={styles.title}>{t('Record Payment')}</Text>

          {/* Currency: only when the hotel takes a second one */}
          {second && methods.find((m) => m.value === method)?.second_currency && (
            <View style={styles.section}>
              <Text variant="titleMedium" style={styles.sectionTitle}>{t('Currency received')}</Text>
              <RadioButton.Group onValueChange={(value) => chooseCurrency(value === second.currency ? value : '')} value={currency || options.currency}>
                {[options.currency, second.currency].map((c: string) => (
                  <RadioButton.Item key={c} value={c} label={c} position="leading" labelStyle={styles.radioLabel} />
                ))}
              </RadioButton.Group>
              <HelperText type="info" visible>{second.rate_text}</HelperText>
            </View>
          )}

          {/* Amount */}
          <View style={styles.section}>
            <Text variant="titleMedium" style={styles.sectionTitle}>{t('Amount received')}</Text>
            <TextInput
              mode="outlined"
              label={t('Amount')}
              placeholder="0.00"
              keyboardType="decimal-pad"
              value={amount}
              onChangeText={setAmount}
              left={<TextInput.Affix text={inSecond ? currency : options.currency || propertyCurrency()} />}
              style={styles.input}
            />
            {inSecond && parseFloat(amount) > 0 && (
              <HelperText type="info" visible>
                {t('Pays {amount} of the bill at {rate}.', { amount: money(paysOfBill(amount, second, due), options.currency), rate: second.rate_text })}
              </HelperText>
            )}
            {toNumber(due) > 0 && (
              <HelperText type="info" visible>
                {second
                  ? t('Balance of the folio: {due} or {second}', { due: money(due), second: inSecondCurrency(second) })
                  : t('Balance of the folio: {due}', { due: money(due) })}
              </HelperText>
            )}
          </View>

          {/* Payment Method */}
          <View style={styles.section}>
            <Text variant="titleMedium" style={styles.sectionTitle}>{t('Payment Method')}</Text>
            <RadioButton.Group onValueChange={chooseMethod} value={method}>
              {methods.map((m) => (
                <RadioButton.Item key={m.value} value={m.value} label={t(m.label)} position="leading" labelStyle={styles.radioLabel} />
              ))}
            </RadioButton.Group>
            {MOBILE_MONEY_METHODS.includes(method) && (
              <HelperText type="info" visible>
                {t("Record money you have already received on the hotel's number. Nothing is sent to the guest's phone.")}
              </HelperText>
            )}
            {method === 'LOYALTY' && (
              <HelperText type="info" visible>
                {t('{points} points, worth up to {amount} on this bill.', { points: options.loyalty?.points, amount: money(options.loyalty?.max_amount) })}
              </HelperText>
            )}
          </View>

          {method === 'CITY_LEDGER' && (
            <View style={styles.section}>
              <Text variant="titleMedium" style={styles.sectionTitle}>{t('Company that pays later *')}</Text>
              <RadioButton.Group
                onValueChange={(value) => setCompanyAccount(Number(value))}
                value={companyAccount ? String(companyAccount) : ''}
              >
                {(options.company_accounts || []).map((a: any) => (
                  <RadioButton.Item
                    key={a.id}
                    value={String(a.id)}
                    position="leading"
                    labelStyle={styles.radioLabel}
                    label={`${a.name}${a.credit_left !== null ? ` · ${t('can still take {amount}', { amount: money(a.credit_left) })}` : ''}`}
                  />
                ))}
              </RadioButton.Group>
            </View>
          )}

          {/* Reference */}
          <View style={styles.section}>
            <TextInput
              mode="outlined"
              label={referenceLabel(method)}
              value={reference}
              onChangeText={setReference}
              maxLength={100}
              autoCapitalize="characters"
              style={styles.input}
            />
          </View>
        </Card.Content>
      </Card>

      {/* Actions */}
      <View style={styles.actions}>
        <Button mode="outlined" onPress={() => navigation.goBack()} style={styles.button}>
          {t('Cancel')}
        </Button>
        <Button
          mode="contained"
          onPress={handleSubmit}
          loading={paymentMutation.isPending}
          disabled={!(parseFloat(amount) > 0) || paymentMutation.isPending}
          icon="check"
          style={styles.button}
        >
          {t('Record Payment')}
        </Button>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: C.page,
  },
  card: {
    margin: 16,
  },
  title: {
    marginBottom: 24,
    fontWeight: '600',
  },
  section: {
    marginBottom: 24,
  },
  sectionTitle: {
    marginBottom: 12,
    fontWeight: '600',
  },
  input: {
    backgroundColor: C.white,
  },
  radioLabel: {
    textAlign: 'left',
  },
  actions: {
    flexDirection: 'row',
    padding: 16,
    gap: 8,
  },
  button: {
    flex: 1,
  },
});
