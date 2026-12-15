import React, { useEffect, useRef, useState } from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Card, Text, Button, TextInput, RadioButton, HelperText } from 'react-native-paper';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { billingApi } from '../../services/apiServices';
import { useNavigation, useRoute } from '@react-navigation/native';
import { ErrorMessage, Loading } from '../../components';
import { money, toNumber } from '../../utils/format';
import { MOBILE_MONEY_METHODS, paymentBody, paymentFormError, referenceLabel } from '../../utils/payments';
import { forgetRecordedKey, isDefiniteAnswer, NO_ANSWER_TEXT, sendOnce } from '../../utils/requestKey';

/** Record a payment on a folio (from check-out) or on an invoice of it. */
export default function PaymentScreen() {
  const navigation = useNavigation();
  const route = useRoute<any>();
  const queryClient = useQueryClient();
  const { invoiceId, folioId } = route.params ?? {};
  const balance = Number(route.params?.balance);
  const scope = `pay.${folioId}`;

  const [method, setMethod] = useState('CASH');
  const [amount, setAmount] = useState(Number.isFinite(balance) && balance > 0 ? balance.toFixed(2) : '');
  const [reference, setReference] = useState('');
  const [companyAccount, setCompanyAccount] = useState<number | null>(null);
  const sending = useRef(false);
  const form = { amount, method, reference, companyAccount };

  // Which methods can pay this folio, the companies that may owe, the guest's points
  const optionsQuery = useQuery({
    queryKey: ['paymentOptions', folioId],
    queryFn: async () => (await billingApi.paymentOptions(folioId)).data,
    enabled: !!folioId,
  });
  const options = optionsQuery.data;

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
      Alert.alert('Success', resp?.data?.replayed ? 'This payment was already recorded.' : 'Payment recorded successfully!', [
        { text: 'OK', onPress: () => navigation.goBack() },
      ]);
    },
    onError: (error: any) => {
      Alert.alert('Error', isDefiniteAnswer(error) ? error?.message || 'Failed to record payment' : NO_ANSWER_TEXT);
    },
    onSettled: () => { sending.current = false; },
  });

  const handleSubmit = () => {
    const problem = paymentFormError(form);
    if (problem) {
      Alert.alert('Error', problem);
      return;
    }
    if (sending.current) return;   // a second tap before the button is disabled
    sending.current = true;
    paymentMutation.mutate();
  };

  if (!folioId) return <ErrorMessage message="No folio selected" />;
  if (optionsQuery.isLoading) return <Loading message="Loading payment methods..." />;
  if (!options) {
    return <ErrorMessage error={optionsQuery.error} message="Failed to load the payment methods" onRetry={optionsQuery.refetch} />;
  }

  const methods: any[] = (options.methods || []).filter((m: any) => m.available);

  return (
    <ScrollView style={styles.container} keyboardShouldPersistTaps="handled">
      <Card style={styles.card}>
        <Card.Content>
          <Text variant="titleLarge" style={styles.title}>Record Payment</Text>

          {/* Amount */}
          <View style={styles.section}>
            <Text variant="titleMedium" style={styles.sectionTitle}>Amount received</Text>
            <TextInput
              mode="outlined"
              label="Amount"
              placeholder="0.00"
              keyboardType="decimal-pad"
              value={amount}
              onChangeText={setAmount}
              left={<TextInput.Affix text="$" />}
              style={styles.input}
            />
            {toNumber(options.balance) > 0 && (
              <HelperText type="info" visible>Balance of the folio: ${money(options.balance)}</HelperText>
            )}
          </View>

          {/* Payment Method */}
          <View style={styles.section}>
            <Text variant="titleMedium" style={styles.sectionTitle}>Payment Method</Text>
            <RadioButton.Group onValueChange={(value) => { setMethod(value); setReference(''); }} value={method}>
              {methods.map((m) => (
                <RadioButton.Item key={m.value} value={m.value} label={m.label} position="leading" labelStyle={styles.radioLabel} />
              ))}
            </RadioButton.Group>
            {MOBILE_MONEY_METHODS.includes(method) && (
              <HelperText type="info" visible>
                Record money you have already received on the hotel's number. Nothing is sent to the guest's phone.
              </HelperText>
            )}
            {method === 'LOYALTY' && (
              <HelperText type="info" visible>
                {options.loyalty?.points} points, worth up to ${money(options.loyalty?.max_amount)} on this bill.
              </HelperText>
            )}
          </View>

          {method === 'CITY_LEDGER' && (
            <View style={styles.section}>
              <Text variant="titleMedium" style={styles.sectionTitle}>Company that pays later *</Text>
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
                    label={`${a.name}${a.credit_left !== null ? ` · can still take $${money(a.credit_left)}` : ''}`}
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
          Cancel
        </Button>
        <Button
          mode="contained"
          onPress={handleSubmit}
          loading={paymentMutation.isPending}
          disabled={!(parseFloat(amount) > 0) || paymentMutation.isPending}
          icon="check"
          style={styles.button}
        >
          Record Payment
        </Button>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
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
    backgroundColor: '#fff',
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
