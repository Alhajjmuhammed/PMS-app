import React, { useState } from 'react';
import { View, StyleSheet, KeyboardAvoidingView, Platform } from 'react-native';
import { TextInput, Button, Text, HelperText } from 'react-native-paper';
import { useAuth } from '../../contexts/AuthContext';
import { isValidMfaCode, normalizeMfaCode } from '../../utils/mfaCode';

export default function MFAScreen() {
  const [code, setCode] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  // Backup codes are 8 characters A-Z0-9, so they need a text keyboard
  const [useBackup, setUseBackup] = useState(false);
  const { mfaPending, completeMFALogin, cancelMFA } = useAuth();

  const handleVerify = async () => {
    if (!mfaPending || loading) return;
    const normalized = normalizeMfaCode(code);
    if (!isValidMfaCode(normalized, useBackup)) {
      setError(useBackup
        ? 'Enter your 8-character backup code'
        : 'Enter the 6-digit verification code');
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
      setError(errorMsg);
    } finally {
      setLoading(false);
    }
  };

  const methodLabel: Record<string, string> = {
    TOTP: 'authenticator app',
    EMAIL: 'email',
    SMS: 'SMS',
  };

  return (
    <KeyboardAvoidingView
      behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
      style={styles.container}
    >
      <View style={styles.content}>
        <Text variant="headlineMedium" style={styles.title}>
          Two-Factor Authentication
        </Text>
        <Text variant="bodyMedium" style={styles.subtitle}>
          {useBackup
            ? 'Enter one of your 8-character backup codes.'
            : `Enter the 6-digit code from your ${methodLabel[mfaPending?.mfa_method ?? ''] ?? 'authenticator'}.`}
        </Text>

        <TextInput
          key={useBackup ? 'backup' : 'otp'}
          label={useBackup ? 'Backup Code' : 'Verification Code'}
          value={code}
          onChangeText={(t) => setCode(normalizeMfaCode(t))}
          mode="outlined"
          keyboardType={useBackup ? 'default' : 'number-pad'}
          autoCapitalize="characters"
          autoCorrect={false}
          style={styles.input}
          accessible
          accessibilityLabel={useBackup ? 'MFA backup code' : 'MFA verification code'}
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
          Verify
        </Button>

        <Button
          mode="text"
          onPress={() => { setUseBackup((b) => !b); setCode(''); setError(''); }}
          disabled={loading}
          style={styles.linkButton}
        >
          {useBackup ? 'Use verification code instead' : 'Use a backup code'}
        </Button>

        <Button mode="text" onPress={cancelMFA} disabled={loading}>
          Back to login
        </Button>
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#fff' },
  content: { flex: 1, justifyContent: 'center', paddingHorizontal: 24 },
  title: { marginBottom: 8, fontWeight: 'bold' },
  subtitle: { marginBottom: 24, color: '#666' },
  input: { marginBottom: 8 },
  button: { marginTop: 8 },
  linkButton: { marginTop: 8 },
});
