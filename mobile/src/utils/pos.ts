/**
 * Cart -> order lines for POST /pos/orders/ (single atomic create-with-items).
 * Merges repeated products and drops non-positive quantities.
 */
export function buildOrderLines(cart: { product: { id: number }; quantity: number }[]): { menu_item: number; quantity: number }[] {
  const byItem = new Map<number, number>();
  for (const line of cart || []) {
    const id = line?.product?.id;
    const qty = Math.floor(Number(line?.quantity) || 0);
    if (id == null || qty <= 0) continue;
    byItem.set(id, (byItem.get(id) || 0) + qty);
  }
  return Array.from(byItem.entries()).map(([menu_item, quantity]) => ({ menu_item, quantity }));
}
