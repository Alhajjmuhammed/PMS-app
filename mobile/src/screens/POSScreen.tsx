import React, { useRef, useState } from 'react';
import { View, StyleSheet, ScrollView, FlatList, Alert } from 'react-native';
import { Text, Card, Button, Chip, Searchbar, FAB } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { posApi } from '../services/apiServices';
import { Loading, ErrorMessage } from '../components';
import { money, toNumber } from '../utils/format';
import { buildOrderLines } from '../utils/pos';
import { C } from '../theme';
import { t } from '../i18n';

export default function POSScreen() {
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedCategory, setSelectedCategory] = useState<number | null>(null);
  const [cart, setCart] = useState<any[]>([]);
  const [selectedOutlet, setSelectedOutlet] = useState<number | null>(null);
  const queryClient = useQueryClient();
  // Synchronous re-entry guard: a fast double tap fires twice before
  // `isPending` re-renders the button as disabled.
  const submittingRef = useRef(false);

  const { data: outlets, isLoading: loadingOutlets, error: outletsError, refetch: refetchOutlets } = useQuery({
    queryKey: ['outlets'],
    queryFn: () => posApi.outlets.list(),
  });

  const { data: menu, isLoading, error, refetch } = useQuery({
    queryKey: ['menu', selectedOutlet],
    queryFn: () => selectedOutlet ? posApi.menu.get(selectedOutlet) : Promise.resolve(null),
    enabled: !!selectedOutlet,
  });

  // One atomic call (POST /pos/orders/ with items): either the whole order is
  // created or nothing is, so a failure can never leave a half-filled order
  // behind that a retry would duplicate.
  const createOrder = useMutation({
    mutationFn: async (lines: { menu_item: number; quantity: number }[]) => {
      if (!selectedOutlet) throw new Error(t('Select an outlet first'));
      return (await posApi.orders.createWithItems({ outlet: selectedOutlet, items: lines })).data;
    },
    onSettled: () => {
      submittingRef.current = false;
    },
    onSuccess: (order: any) => {
      queryClient.invalidateQueries({ queryKey: ['orders'] });
      queryClient.invalidateQueries({ queryKey: ['posOrders'] });
      setCart([]);
      Alert.alert(t('Order Created'), t('Order {number} total {total}', { number: order?.order_number ?? '', total: money(order?.total) }));
    },
    onError: (err: any) => {
      Alert.alert(t('Error'), err?.message || t('Failed to create order'));
    },
  });

  const addToCart = (product: any) => {
    const existing = cart.find(item => item.product.id === product.id);
    if (existing) {
      setCart(cart.map(item =>
        item.product.id === product.id
          ? { ...item, quantity: item.quantity + 1 }
          : item
      ));
    } else {
      setCart([...cart, { product, quantity: 1, unit_price: product.price }]);
    }
  };

  const removeFromCart = (productId: number) => {
    setCart(cart.filter(item => item.product.id !== productId));
  };

  const updateQuantity = (productId: number, quantity: number) => {
    if (quantity <= 0) {
      removeFromCart(productId);
    } else {
      setCart(cart.map(item =>
        item.product.id === productId ? { ...item, quantity } : item
      ));
    }
  };

  const calculateTotal = () => {
    return cart.reduce((sum, item) => sum + toNumber(item.unit_price) * item.quantity, 0);
  };

  const handleCheckout = () => {
    if (!selectedOutlet || cart.length === 0) return;
    if (submittingRef.current || createOrder.isPending) return;
    const lines = buildOrderLines(cart);
    if (lines.length === 0) return;
    submittingRef.current = true;
    createOrder.mutate(lines);
  };

  // Menu endpoint returns { outlet, categories: [{ ..., items: [...] }] }
  const categories: any[] = Array.isArray(menu?.data?.categories) ? menu.data.categories : [];
  const menuItems: any[] = categories.flatMap((cat: any) =>
    (Array.isArray(cat.items) ? cat.items : []).filter((i: any) => i.is_available !== false)
  );
  const outletList: any[] = Array.isArray(outlets?.data) ? outlets.data : outlets?.data?.results || [];

  const filteredProducts = menuItems.filter((p: any) => {
    const matchesSearch = String(p.name ?? '').toLowerCase().includes(searchQuery.toLowerCase());
    const matchesCategory = !selectedCategory || p.category === selectedCategory;
    return matchesSearch && matchesCategory;
  });

  if (!selectedOutlet) {
    if (loadingOutlets) return <Loading message={t('Loading outlets...')} />;
    if (outletsError) {
      return <ErrorMessage error={outletsError} message={t('Failed to load outlets')} onRetry={refetchOutlets} />;
    }
    return (
      <View style={styles.container}>
        <Text variant="headlineSmall" style={styles.title}>{t('Select an Outlet')}</Text>
        <ScrollView>
          {outletList.length === 0 && (
            <Text style={styles.title}>{t('No outlets are set up for this property.')}</Text>
          )}
          {outletList.map((outlet: any) => (
            <Card key={outlet.id} style={styles.outletCard} onPress={() => setSelectedOutlet(outlet.id)}>
              <Card.Title title={outlet.name} subtitle={outlet.location || outlet.outlet_type || ''} />
            </Card>
          ))}
        </ScrollView>
      </View>
    );
  }

  if (isLoading) return <Loading message={t('Loading menu...')} />;
  if (error) return <ErrorMessage error={error} message={t('Failed to load menu')} onRetry={refetch} />;

  return (
    <View style={styles.container}>
      <View style={styles.leftPanel}>
        <Searchbar
          placeholder={t('Search products...')}
          onChangeText={setSearchQuery}
          value={searchQuery}
          style={styles.searchbar}
        />

        {/* Categories */}
        <ScrollView horizontal style={styles.categories}>
          <Chip
            selected={!selectedCategory}
            mode={!selectedCategory ? 'flat' : 'outlined'}
            onPress={() => setSelectedCategory(null)}
            style={styles.categoryChip}
          >
            {t('All')}
          </Chip>
          {categories.map((cat: any) => (
            <Chip
              key={cat.id}
              selected={selectedCategory === cat.id}
              mode={selectedCategory === cat.id ? 'flat' : 'outlined'}
              onPress={() => setSelectedCategory(cat.id)}
              style={styles.categoryChip}
            >
              {cat.name}
            </Chip>
          ))}
        </ScrollView>

        {/* Products Grid */}
        <FlatList
          data={filteredProducts}
          numColumns={2}
          keyExtractor={(item, index) => String(item.id ?? index)}
          renderItem={({ item }) => (
            <Card style={styles.productCard} onPress={() => addToCart(item)}>
              <Card.Content>
                <Text variant="titleMedium" numberOfLines={2}>{item.name}</Text>
                {!!item.category_name && (
                  <Text variant="bodySmall" style={styles.productCode}>{item.category_name}</Text>
                )}
                <Text variant="titleLarge" style={styles.price}>{money(item.price)}</Text>
              </Card.Content>
            </Card>
          )}
          contentContainerStyle={styles.productGrid}
        />
      </View>

      {/* Cart Panel */}
      <View style={styles.rightPanel}>
        <Card style={styles.cartCard}>
          <Card.Title title={t('Current Order')} subtitle={t('{count} items', { count: cart.length })} />
          <Card.Content>
            <ScrollView style={styles.cartItems}>
              {cart.map((item) => (
                <View key={item.product.id} style={styles.cartItem}>
                  <View style={styles.cartItemInfo}>
                    <Text variant="bodyMedium">{item.product.name}</Text>
                    <Text variant="bodySmall">{`${money(item.unit_price)} × ${item.quantity}`}</Text>
                  </View>
                  <View style={styles.cartItemActions}>
                    <Button onPress={() => updateQuantity(item.product.id, item.quantity - 1)}>
                      -
                    </Button>
                    <Text>{String(item.quantity)}</Text>
                    <Button onPress={() => updateQuantity(item.product.id, item.quantity + 1)}>
                      +
                    </Button>
                  </View>
                  <Text variant="titleMedium" style={styles.itemTotal}>
                    {money(toNumber(item.unit_price) * item.quantity)}
                  </Text>
                </View>
              ))}
            </ScrollView>

            <View style={styles.total}>
              <Text variant="headlineSmall">{t('Total:')}</Text>
              <Text variant="headlineMedium" style={styles.totalAmount}>
                {money(calculateTotal())}
              </Text>
            </View>
          </Card.Content>
          <Card.Actions>
            <Button onPress={() => setCart([])} disabled={cart.length === 0 || createOrder.isPending}>
              {t('Clear')}
            </Button>
            <Button
              mode="contained"
              onPress={handleCheckout}
              disabled={cart.length === 0 || createOrder.isPending}
              loading={createOrder.isPending}
            >
              {t('Checkout')}
            </Button>
          </Card.Actions>
        </Card>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    flexDirection: 'row',
    backgroundColor: C.page,
    padding: 16,
  },
  title: {
    marginBottom: 16,
  },
  outletCard: {
    marginBottom: 12,
  },
  leftPanel: {
    flex: 2,
    padding: 16,
  },
  rightPanel: {
    flex: 1,
    padding: 16,
    borderLeftWidth: 1,
    borderLeftColor: C.line,
  },
  searchbar: {
    marginBottom: 12,
  },
  categories: {
    marginBottom: 12,
    maxHeight: 50,
  },
  categoryChip: {
    marginRight: 8,
  },
  productGrid: {
    paddingBottom: 16,
  },
  productCard: {
    flex: 1,
    margin: 8,
    maxWidth: '48%',
  },
  productCode: {
    color: C.muted,
    marginTop: 4,
  },
  price: {
    color: C.sky,
    fontWeight: 'bold',
    marginTop: 8,
  },
  cartCard: {
    flex: 1,
  },
  cartItems: {
    maxHeight: 400,
  },
  cartItem: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 12,
    borderBottomWidth: 1,
    borderBottomColor: C.line,
  },
  cartItemInfo: {
    flex: 1,
  },
  cartItemActions: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  itemTotal: {
    marginLeft: 12,
    minWidth: 80,
    textAlign: 'right',
  },
  total: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginTop: 20,
    paddingTop: 20,
    borderTopWidth: 2,
    borderTopColor: C.sky,
  },
  totalAmount: {
    color: C.sky,
    fontWeight: 'bold',
  },
});
