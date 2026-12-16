import { Text } from 'react-native';
import { StatusBar } from 'expo-status-bar';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { PaperProvider } from 'react-native-paper';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { NavigationContainer } from '@react-navigation/native';
import RootNavigator from './src/navigation/RootNavigator';
import { navigationRef } from './src/navigation/navigationRef';
import { AuthProvider } from './src/contexts/AuthContext';
import { ErrorBoundary } from './src/components';
import { ConnectionBar } from './src/components/ConnectionBar';
import { NotificationProvider } from './src/components/NotificationProvider';
import { shouldRetryQuery } from './src/utils/queryRetry';
import { useLanguage } from './src/i18n';
import { ADDRESS_ERROR } from './src/config/env';
import { navigationTheme, paperTheme } from './src/theme';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: shouldRetryQuery,
      retryDelay: 1000,
      staleTime: 5 * 60 * 1000, // 5 minutes
    },
  },
});

/** Another language: the screens are drawn again (from the first one), so every t() is re-read. */
function Navigation() {
  return (
    <NavigationContainer key={useLanguage()} ref={navigationRef} theme={navigationTheme}>
      <RootNavigator />
      <StatusBar style="dark" />
    </NavigationContainer>
  );
}

export default function App() {
  // for whoever made the build, so not translated
  if (ADDRESS_ERROR) return <Text style={{ margin: 40, fontSize: 16 }}>{ADDRESS_ERROR}</Text>;
  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <PaperProvider theme={paperTheme}>
          <SafeAreaProvider>
            <AuthProvider>
              <NotificationProvider>
                <Navigation />
                <ConnectionBar />
              </NotificationProvider>
            </AuthProvider>
          </SafeAreaProvider>
        </PaperProvider>
      </QueryClientProvider>
    </ErrorBoundary>
  );
}
