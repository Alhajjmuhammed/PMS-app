// Mock Expo modules
jest.mock('expo-secure-store', () => ({
  getItemAsync: jest.fn(async () => undefined),
  setItemAsync: jest.fn(async () => undefined),
  deleteItemAsync: jest.fn(async () => undefined),
}))

jest.mock('expo-constants', () => ({
  default: {
    expoConfig: {
      extra: {
        apiUrl: 'http://localhost:8000',
      },
    },
  },
}))

// async-storage is not a dependency of the app (tokens live in SecureStore);
// virtual so the setup does not fail when the package is not installed.
jest.mock('@react-native-async-storage/async-storage', () =>
  require('@react-native-async-storage/async-storage/jest/async-storage-mock'),
  { virtual: true }
)

// Mock React Native modules (these paths no longer exist in RN 0.81 - virtual
// so the setup does not fail; jest-expo already handles native animations)
jest.mock('react-native/Libraries/Animated/NativeAnimatedHelper', () => ({}), { virtual: true })

// Silence the warning: Animated: `useNativeDriver` is not supported
jest.mock('react-native/Libraries/Animated/src/NativeAnimatedHelper', () => ({}), { virtual: true })

// Mock Alert
jest.mock('react-native', () => {
  const RN = jest.requireActual('react-native')
  RN.Alert.alert = jest.fn()
  return RN
})

// Asks before typed work is lost: needs a real navigator (see hooks/__tests__/useTypedWork.test.tsx)
jest.mock('./src/hooks/useTypedWork', () => ({
  useTypedWork: () => () => undefined,
  differs: (a, b) => JSON.stringify(a) !== JSON.stringify(b),
}))

// Global test setup
global.__DEV__ = true
