import React, { useState } from 'react';
import { View, StyleSheet, ScrollView, KeyboardAvoidingView, Platform } from 'react-native';
import { TextInput, Button, Text, HelperText, SegmentedButtons } from 'react-native-paper';
import { useAuth } from '../../contexts/AuthContext';
import { validators, sanitizeInput } from '../../utils/validation';
import { LANGUAGES, Language, getLanguage, msg, setDeviceLanguage, t } from '../../i18n';
import { Logo } from '../../components/Logo';
import { C } from '../../theme';

export default function LoginScreen() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const { login } = useAuth();

  const handleLogin = async () => {
    // Validate email
    const emailValidation = validators.email(email);
    if (!emailValidation.isValid) {
      setError(emailValidation.error || t('Invalid email'));
      return;
    }

    // Validate password
    const passwordValidation = validators.required(password, msg('Password'));
    if (!passwordValidation.isValid) {
      setError(passwordValidation.error || t('Password is required'));
      return;
    }

    setLoading(true);
    setError('');

    try {
      console.log('Attempting login with:', email);
      // Sanitize email before sending
      const sanitizedEmail = sanitizeInput.toLowerCase(email);
      await login(sanitizedEmail, password);
      console.log('Login successful!');
    } catch (err: any) {
      console.error('Login error:', err);
      console.error('Error response:', err.response);
      const errorMsg = err.response?.data?.error 
        || err.response?.data?.detail 
        || err.message 
        || 'Login failed. Please check your credentials.';
      setError(t(errorMsg));
    } finally {
      setLoading(false);
    }
  };

  return (
    <KeyboardAvoidingView
      behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
      style={styles.container}
    >
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <View style={styles.header}>
          <Logo width={190} />
          <Text variant="headlineSmall" style={styles.title}>
            {t('Hotel PMS')}
          </Text>
          <Text variant="bodyLarge" style={styles.subtitle}>
            {t('Staff Mobile App')}
          </Text>
        </View>

        {/* Kept on this phone; a user's own choice (Profile) wins once he is signed in. */}
        <SegmentedButtons
          value={getLanguage()}
          onValueChange={(code) => setDeviceLanguage(code as Language)}
          buttons={LANGUAGES.map(({ code, name }) => ({ value: code, label: name }))}
          style={styles.input}
        />

        <View style={styles.form}>
          <TextInput
            label={t('Email')}
            value={email}
            onChangeText={setEmail}
            mode="outlined"
            keyboardType="email-address"
            autoCapitalize="none"
            style={styles.input}
            accessible={true}
            accessibilityLabel={t('Email address input field')}
            accessibilityHint={t('Enter your email address to log in')}
          />

          <TextInput
            label={t('Password')}
            value={password}
            onChangeText={setPassword}
            mode="outlined"
            secureTextEntry
            style={styles.input}
            accessible={true}
            accessibilityLabel={t('Password input field')}
            accessibilityHint={t('Enter your password to log in')}
          />

          {error ? (
            <HelperText type="error" visible={true} accessible={true} accessibilityLabel={t('Login error message')}>
              {error}
            </HelperText>
          ) : null}

          <Button
            mode="contained"
            onPress={handleLogin}
            loading={loading}
            disabled={loading}
            style={styles.button}
            accessible={true}
            accessibilityLabel={t('Login button')}
            accessibilityHint={t('Double tap to log in to the application')}
            accessibilityRole="button"
          >
            {t('Sign in')}
          </Button>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: C.white,
  },
  content: {
    flexGrow: 1,
    justifyContent: 'center',
    padding: 24,
    width: '100%',
    maxWidth: 440,
    alignSelf: 'center',
  },
  header: {
    alignItems: 'center',
    marginBottom: 32,
  },
  title: {
    color: C.ink,
    fontWeight: 'bold',
    marginTop: 24,
  },
  subtitle: {
    color: C.muted,
    marginTop: 4,
  },
  form: {
    width: '100%',
  },
  input: {
    marginBottom: 16,
  },
  button: {
    marginTop: 8,
    paddingVertical: 4,
  },
});
