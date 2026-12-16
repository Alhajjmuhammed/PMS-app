import React, { useState } from 'react';
import { View, StyleSheet, KeyboardAvoidingView, Platform } from 'react-native';
import { TextInput, Button, Text, HelperText } from 'react-native-paper';
import { useAuth } from '../../contexts/AuthContext';
import { isValidMfaCode, normalizeMfaCode } from '../../utils/mfaCode';
import { t } from '../../i18n';
import { Logo } from '../../components/Logo';
import { C } from '../../theme';

export default function MFAScreen() {
  const [code, setCode] = useState('');
  const [loading, setLoading] = useState(false);
  const { mfaPending, completeMFALogin, cancelMFA } = useAuth();
  const notSent = mfaPending?.code_sent === false;
  const [error, setError] = useState(notSent
    ? t('The code could not be sent. Enter one of your 8-character backup codes, or ask your administrator.') : '');
  // Backup codes are 8 characters A-Z0-9, so they need a text keyboard
  const [useBackup, setUseBackup] = useState(notSent);

  const handleVerify = async () => {
    if (!mfaPending || loading) return;
    const normalized = normalizeMfaCode(code);
    if (!isValidMfaCode(normalized, useBackup)) {
      setError(useBackup
        ? t('Enter your 8-character backup code')
        : t('Enter the 6-digit verification code'));
      return;
    }
    setLoading(true);
    setError('');
    try {
      await completeMFALogin(mfaPending.mfa_token, normalized);
    } catch (err: any) {
      const errorMsg =
        err.response?.data?.error ||
        err.response?.data?.detail ||
        err.message ||
        'Invalid code. Please try again.';
      setError(t(errorMsg));
    } finally {
      setLoading(false);
    }
  };

  const methodLabel: Record<string, string> = {
    TOTP: t('authenticator app'),
    EMAIL: t('email'),
    SMS: 'SMS',
  };

  return (
    <KeyboardAvoidingView
      behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
      style={styles.container}
    >
      <View style={styles.content}>
        <Logo width={150} />
        <Text variant="headlineSmall" style={styles.title}>
          {t('Two-Factor Authentication')}
        </Text>
        <Text variant="bodyMedium" style={styles.subtitle}>
          {useBackup
            ? t('Enter one of your 8-character backup codes.')
            : t('Enter the 6-digit code from your {methodLabel}.', { methodLabel: methodLabel[mfaPending?.mfa_method ?? ''] ?? t('authenticator app') })}
        </Text>

        <TextInput
          key={useBackup ? 'backup' : 'otp'}
          label={useBackup ? t('Backup Code') : t('Verification Code')}
          value={code}
          onChangeText={(text) => setCode(normalizeMfaCode(text))}
          mode="outlined"
          keyboardType={useBackup ? 'default' : 'number-pad'}
          autoCapitalize="characters"
          autoCorrect={false}
          style={styles.input}
          accessible
          accessibilityLabel={useBackup ? t('MFA backup code') : t('MFA verification code')}
        />

        {error ? (
          <HelperText type="error" visible>
            {error}
          </HelperText>
        ) : null}

        <Button
          mode="contained"
          onPress={handleVerify}
          loading={loading}
          disabled={loading}
          style={styles.button}
        >
          {t('Verify')}
        </Button>

        <Button
          mode="text"
          onPress={() => { setUseBackup((b) => !b); setCode(''); setError(''); }}
          disabled={loading}
          style={styles.linkButton}
        >
          {useBackup ? t('Use verification code instead') : t('Use a backup code')}
        </Button>

        <Button mode="text" onPress={cancelMFA} disabled={loading}>
          {t('Back to login')}
        </Button>
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: C.white },
  content: { flex: 1, justifyContent: 'center', padding: 24, width: '100%', maxWidth: 440, alignSelf: 'center' },
  title: { marginTop: 24, marginBottom: 8, fontWeight: 'bold' },
  subtitle: { marginBottom: 24, color: C.muted },
  input: { marginBottom: 8 },
  button: { marginTop: 8 },
  linkButton: { marginTop: 8 },
});
