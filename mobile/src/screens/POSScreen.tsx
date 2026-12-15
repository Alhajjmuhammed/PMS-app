import React, { useRef, useState } from 'react';
import { View, StyleSheet, ScrollView, FlatList, Alert, useWindowDimensions } from 'react-native';
import { Text, Card, Button, Chip, IconButton, Modal, Portal, Searchbar } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { posApi } from '../services/apiServices';
import { Loading, ErrorMessage } from '../components';
import { money, toNumber } from '../utils/format';
import { buildOrderLines, cartCount, posLayout } from '../utils/pos';

export default function POSScreen() {
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedCategory, setSelectedCategory] = useState<number | null>(null);
  const [cart, setCart] = useState<any[]>([]);
  const [selectedOutlet, setSelectedOutlet] = useState<number | null>(null);
  const [cartOpen, setCartOpen] = useState(false);
  const { width, height } = useWindowDimensions();
  const layout = posLayout(width);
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
      if (!selectedOutlet) throw new Error('Select an outlet first');
      return (await posApi.orders.createWithItems({ outlet: selectedOutlet, items: lines })).data;
    },
    onSettled: () => {
      submittingRef.current = false;
    },
    onSuccess: (order: any) => {
      queryClient.invalidateQueries({ queryKey: ['orders'] });
      queryClient.invalidateQueries({ queryKey: ['posOrders'] });
      setCart([]);
      setCartOpen(false);
      Alert.alert('Order Created', `Order ${order?.order_number ?? ''} total ${money(order?.total)}`);
    },
    onError: (err: any) => {
      Alert.alert('Error', err?.message || 'Failed to create order');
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
    if (loadingOutlets) return <Loading message="Loading outlets..." />;
    if (outletsError) {
      return <ErrorMessage error={outletsError} message="Failed to load outlets" onRetry={refetchOutlets} />;
    }
    return (
      <View style={[styles.container, styles.outlets]}>
        <Text variant="headlineSmall" style={styles.title}>Select an Outlet</Text>
        <ScrollView>
          {outletList.length === 0 && (
            <Text style={styles.title}>No outlets are set up for this property.</Text>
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

  if (isLoading) return <Loading message="Loading menu..." />;
  if (error) return <ErrorMessage error={error} message="Failed to load menu" onRetry={refetch} />;

  const cartLines = cart.map((item) => (
    <View key={item.product.id} style={styles.cartItem}>
      <View style={styles.cartItemInfo}>
        <Text variant="bodyMedium">{item.product.name}</Text>
        <Text variant="bodySmall">{`${money(item.unit_price)} × ${item.quantity}`}</Text>
      </View>
      <IconButton
        icon="minus" size={18} mode="outlined" style={styles.step}
        accessibilityLabel={`One less ${item.product.name}`}
        disabled={createOrder.isPending}
        onPress={() => updateQuantity(item.product.id, item.quantity - 1)}
      />
      <Text style={styles.quantity}>{String(item.quantity)}</Text>
      <IconButton
        icon="plus" size={18} mode="outlined" style={styles.step}
        accessibilityLabel={`One more ${item.product.name}`}
        disabled={createOrder.isPending}
        onPress={() => updateQuantity(item.product.id, item.quantity + 1)}
      />
      <Text variant="titleSmall" style={styles.itemTotal}>
        {money(toNumber(item.unit_price) * item.quantity)}
      </Text>
    </View>
  ));

  const cartPanel = (
    <View style={styles.cart}>
      <View style={styles.cartHeader}>
        <View>
          <Text variant="titleLarge">Current Order</Text>
          <Text variant="bodySmall">{`${cartCount(cart)} items`}</Text>
        </View>
        {!layout.sideCart && <IconButton icon="close" accessibilityLabel="Back to the menu" onPress={() => setCartOpen(false)} />}
      </View>
      <ScrollView style={styles.cartItems}>
        {cart.length === 0 ? <Text style={styles.cartEmpty}>Tap a product to add it.</Text> : cartLines}
      </ScrollView>
      <View style={styles.total}>
        <Text variant="titleLarge">Total:</Text>
        <Text variant="titleLarge" style={styles.totalAmount}>{money(calculateTotal())}</Text>
      </View>
      <View style={styles.cartActions}>
        <Button
          onPress={() => { setCart([]); setCartOpen(false); }}
          disabled={cart.length === 0 || createOrder.isPending}
        >
          Clear
        </Button>
        <Button
          mode="contained"
          onPress={handleCheckout}
          disabled={cart.length === 0 || createOrder.isPending}
          loading={createOrder.isPending}
        >
          Checkout
        </Button>
      </View>
    </View>
  );

  return (
    <View style={[styles.container, layout.sideCart && styles.sideBySide]}>
      <View style={styles.menu}>
        <Searchbar
          placeholder="Search products..."
          onChangeText={setSearchQuery}
          value={searchQuery}
          style={styles.searchbar}
        />

        {/* Categories */}
        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.categories}>
          <Chip
            selected={!selectedCategory}
            onPress={() => setSelectedCategory(null)}
            style={styles.categoryChip}
          >
            All
          </Chip>
          {categories.map((cat: any) => (
            <Chip
              key={cat.id}
              selected={selectedCategory === cat.id}
              onPress={() => setSelectedCategory(cat.id)}
              style={styles.categoryChip}
            >
              {cat.name}
            </Chip>
          ))}
        </ScrollView>

        {/* Products: one per row on a phone, a grid where there is room */}
        <FlatList
          key={layout.columns}   // (the number of columns cannot change on the fly)
          data={filteredProducts}
          numColumns={layout.columns}
          keyExtractor={(item, index) => String(item.id ?? index)}
          renderItem={({ item }) => {
            const inCart = cart.find((line) => line.product.id === item.id)?.quantity;
            return (
              <Card
                style={[styles.productCard, { maxWidth: `${100 / layout.columns}%` }]}
                onPress={() => addToCart(item)}
                accessibilityLabel={`Add ${item.name}`}
              >
                <Card.Content style={layout.columns === 1 && styles.productRow}>
                  <View style={layout.columns === 1 && styles.productName}>
                    <Text variant="titleMedium" numberOfLines={2}>{item.name}</Text>
                    {!!item.category_name && (
                      <Text variant="bodySmall" style={styles.productCode}>{item.category_name}</Text>
                    )}
                  </View>
                  <Text variant="titleMedium" style={styles.price}>{money(item.price)}</Text>
                  {!!inCart && <Text variant="labelLarge" style={styles.inCart}>{`× ${inCart}`}</Text>}
                </Card.Content>
              </Card>
            );
          }}
          contentContainerStyle={styles.productGrid}
          ListEmptyComponent={<Text style={styles.cartEmpty}>No products found</Text>}
        />
      </View>

      {layout.sideCart ? <View style={styles.sidePanel}>{cartPanel}</View> : (
        <>
          {cart.length > 0 && (
            <View style={styles.cartBar}>
              <Button mode="contained" icon="cart" onPress={() => setCartOpen(true)} contentStyle={styles.cartButton}>
                {`Order: ${cartCount(cart)} items · ${money(calculateTotal())}`}
              </Button>
            </View>
          )}
          <Portal>
            <Modal
              visible={cartOpen}
              onDismiss={() => setCartOpen(false)}
              style={styles.sheetHolder}
              contentContainerStyle={[styles.sheet, { height: Math.round(height * 0.8) }]}
            >
              {cartPanel}
            </Modal>
          </Portal>
        </>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
  },
  sideBySide: {
    flexDirection: 'row',
  },
  outlets: {
    padding: 16,
  },
  title: {
    marginBottom: 16,
  },
  outletCard: {
    marginBottom: 12,
  },
  menu: {
    flex: 2,
    paddingHorizontal: 12,
    paddingTop: 12,
  },
  sidePanel: {
    flex: 1,
    minWidth: 320,
    backgroundColor: '#fff',
    borderLeftWidth: 1,
    borderLeftColor: '#e0e0e0',
  },
  searchbar: {
    marginBottom: 12,
  },
  categories: {
    marginBottom: 8,
    flexGrow: 0,
    flexShrink: 0,   // (a long menu below would squash the row)
  },
  categoryChip: {
    marginRight: 8,
  },
  productGrid: {
    paddingBottom: 16,
  },
  productCard: {
    flex: 1,
    margin: 4,
  },
  productRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  productName: {
    flex: 1,
  },
  productCode: {
    color: '#666',
    marginTop: 2,
  },
  price: {
    color: '#2196f3',
    fontWeight: 'bold',
  },
  inCart: {
    color: '#4caf50',
  },
  cartBar: {
    padding: 12,
    backgroundColor: '#fff',
    borderTopWidth: 1,
    borderTopColor: '#e0e0e0',
  },
  cartButton: {
    minHeight: 48,
  },
  sheetHolder: {
    justifyContent: 'flex-end',
  },
  sheet: {
    backgroundColor: '#fff',
    borderTopLeftRadius: 16,
    borderTopRightRadius: 16,
  },
  cart: {
    flex: 1,
    padding: 16,
  },
  cartHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  cartItems: {
    flex: 1,
    marginTop: 8,
  },
  cartEmpty: {
    padding: 16,
    textAlign: 'center',
    color: '#666',
  },
  cartItem: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 8,
    borderBottomWidth: 1,
    borderBottomColor: '#e0e0e0',
  },
  cartItemInfo: {
    flex: 1,
  },
  step: {
    margin: 0,
    width: 40,
    height: 40,
  },
  quantity: {
    minWidth: 28,
    textAlign: 'center',
  },
  itemTotal: {
    marginLeft: 8,
    minWidth: 72,
    textAlign: 'right',
  },
  total: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginTop: 12,
    paddingTop: 12,
    borderTopWidth: 2,
    borderTopColor: '#2196f3',
  },
  totalAmount: {
    color: '#2196f3',
    fontWeight: 'bold',
  },
  cartActions: {
    flexDirection: 'row',
    justifyContent: 'flex-end',
    gap: 8,
    marginTop: 12,
  },
});
