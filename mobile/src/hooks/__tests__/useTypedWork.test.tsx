/** Going back from a form with something typed in it asks first. */
import React from 'react';
import { Alert, Text } from 'react-native';
import { act, create } from 'react-test-renderer';
import { NavigationContainer, StackActions, createNavigationContainerRef } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';

const { useTypedWork } = jest.requireActual('../useTypedWork');
const Stack = createNativeStackNavigator();
let saved: () => void;
let dirty = true;
const Form = () => { saved = useTypedWork(dirty); return <Text>form</Text>; };
const List = () => <Text>list</Text>;

async function openForm() {
  const ref = createNavigationContainerRef<any>();
  await act(async () => {
    create(
      <NavigationContainer ref={ref}>
        <Stack.Navigator><Stack.Screen name="List" component={List} /><Stack.Screen name="Form" component={Form} /></Stack.Navigator>
      </NavigationContainer>,
    );
  });
  await act(async () => { ref.dispatch(StackActions.push('Form')); });
  return ref;
}
const back = (ref: any) => act(async () => { ref.goBack(); });
const name = (ref: any) => ref.getCurrentRoute()?.name;

beforeEach(() => { (Alert.alert as jest.Mock).mockClear(); dirty = true; });

it('stays until the person chooses to leave', async () => {
  const ref = await openForm();
  await back(ref);
  expect(name(ref)).toBe('Form');
  const buttons = (Alert.alert as jest.Mock).mock.calls[0][2];
  await act(async () => { buttons.find((b: any) => b.style === 'destructive').onPress(); });
  expect(name(ref)).toBe('List');
});

it('does not ask after saving, nor when nothing was typed', async () => {
  let ref = await openForm();
  saved();
  await back(ref);
  expect(name(ref)).toBe('List');
  dirty = false;
  ref = await openForm();
  await back(ref);
  expect(name(ref)).toBe('List');
  expect(Alert.alert).not.toHaveBeenCalled();
});
