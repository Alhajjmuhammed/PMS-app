import React from 'react';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { useAuth } from '../contexts/AuthContext';
import { ActivityIndicator, View } from 'react-native';

// Screens
import LoginScreen from '../screens/auth/LoginScreen';
import MFAScreen from '../screens/auth/MFAScreen';
import MainNavigator from './MainNavigator';
import { Logo } from '../components/Logo';
import { C } from '../theme';

const Stack = createNativeStackNavigator();

export default function RootNavigator() {
  const { user, isLoading, mfaPending } = useAuth();

  if (isLoading) {
    return (
      <View style={{ flex: 1, justifyContent: 'center', alignItems: 'center', gap: 24, backgroundColor: C.white }}>
        <Logo width={170} />
        <ActivityIndicator size="large" color={C.brand} />
      </View>
    );
  }

  return (
    <Stack.Navigator screenOptions={{ headerShown: false }}>
      {user ? (
        <Stack.Screen name="Main" component={MainNavigator} />
      ) : mfaPending ? (
        <Stack.Screen name="MFA" component={MFAScreen} />
      ) : (
        <Stack.Screen name="Login" component={LoginScreen} />
      )}
    </Stack.Navigator>
  );
}
