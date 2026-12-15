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

/** How many pieces are in the cart ("3 items"). */
export const cartCount = (cart: { quantity: number }[]): number =>
  cart.reduce((sum, line) => sum + (Number(line.quantity) || 0), 0);

/** Width (dp) from which the order stands beside the menu; below it opens as a sheet. */
export const SIDE_CART_WIDTH = 840;

/** The order screen for a window width: products per row, and where the order is shown. */
export function posLayout(width: number): { columns: number; sideCart: boolean } {
  return { columns: width < 480 ? 1 : width < 1100 ? 2 : 3, sideCart: width >= SIDE_CART_WIDTH };
}
