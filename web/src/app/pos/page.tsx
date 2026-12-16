'use client';

import { useEffect, useState, useCallback } from 'react';
import Layout from '@/components/Layout';
import { formatMoney } from '@/lib/format';
import api from '@/lib/api';
import { useAuth } from '@/contexts/AuthContext';
import { moduleOn } from '@/lib/permissions';
import { apiErrorMessage } from '@/lib/apiErrors';
import { clearRequestKey, sendError, sendOnce } from '@/lib/requestKey';
import {
  ShoppingCartIcon,
  CurrencyDollarIcon,
  PlusIcon,
  MinusIcon,
  CheckCircleIcon,
  HomeModernIcon,
  ClockIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, Tabs, EmptyState, Toast, labelClass, inputClass,
} from '@/components/ui';
import { t } from '@/lib/i18n';
import { useLatest } from '@/lib/useLatest';
import { useUnsaved } from '@/lib/unsaved';

interface Outlet { id: number; name: string; outlet_type: string; }
interface Category { id: number; name: string; outlet: number; }
interface MenuItem { id: number; name: string; price: string; description: string; is_available: boolean; category: number; category_name: string; }
interface CartItem extends MenuItem { quantity: number; }
interface Order {
  id: number; order_number: string; outlet_name: string; status: string;
  total: string; subtotal: string; tax_amount: string; discount: string;
  table_number: string; guest_name: string; room_number: string;
  covers: number; is_posted_to_room: boolean; created_at: string;
  items: { id: number; menu_item_name: string; quantity: number; unit_price: string; amount: string; }[];
}
interface DashboardStats {
  open_orders: number; orders_today: number; revenue_today: string;
  covers_today: number; avg_check_size: string; top_selling_items: { name: string; quantity: number; amount: number; }[];
}

type Tab = 'order' | 'orders' | 'dashboard';

const cardClass = 'bg-white rounded-2xl border border-slate-100 shadow-sm';

export default function POSPage() {
  const { can, user } = useAuth();
  // pos.view: see outlets, open orders, dashboard. pos.order: take, close and post orders.
  const canOrder = can('pos.order');
  // Posting to a room writes into the guest's folio: the server refuses when billing is switched off.
  const billingOn = moduleOn(user, 'billing');

  const [activeTab, setActiveTab] = useState<Tab>(canOrder ? 'order' : 'orders');
  const [outlets, setOutlets] = useState<Outlet[]>([]);
  const [selectedOutlet, setSelectedOutlet] = useState<number | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [selectedCategory, setSelectedCategory] = useState<number | null>(null);
  const [menuItems, setMenuItems] = useState<MenuItem[]>([]);
  const [cart, setCart] = useState<CartItem[]>([]);
  useUnsaved(cart.length > 0);
  const [openOrders, setOpenOrders] = useState<Order[]>([]);
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [selectedOrder, setSelectedOrder] = useState<Order | null>(null);

  // Order form
  const [tableNumber, setTableNumber] = useState('');
  const [guestName, setGuestName] = useState('');
  const [roomNumber, setRoomNumber] = useState('');
  const [covers, setCovers] = useState(1);
  const [notes, setNotes] = useState('');

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [postingRoom, setPostingRoom] = useState<number | null>(null);
  const [toast, setToast] = useState<{ message: string; type: 'success' | 'error' } | null>(null);

  const showToast = (message: string, type: 'success' | 'error' = 'success') => setToast({ message, type });

  // Auto-dismiss the toast after 3.5s (restarts for each new message)
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 3500);
    return () => clearTimeout(timer);
  }, [toast]);

  const loadOutlets = useCallback(async () => {
    try {
      const r = await api.get('/api/v1/pos/outlets/');
      const list: Outlet[] = r.data.results || r.data;
      setOutlets(list);
      if (list.length > 0 && !selectedOutlet) setSelectedOutlet(list[0].id);
    } catch (e) { showToast(apiErrorMessage(e, t('Failed to load outlets')), 'error'); }
  }, []);

  const loadCategories = useCallback(async (outletId: number) => {
    try {
      const r = await api.get(`/api/v1/pos/categories/?outlet=${outletId}`);
      const list: Category[] = r.data.results || r.data;
      setCategories(list);
      setSelectedCategory(list.length > 0 ? list[0].id : null);
    } catch (e) { setCategories([]); showToast(apiErrorMessage(e, t('Failed to load the menu categories')), 'error'); }
  }, []);

  const asking = useLatest();
  const loadMenuItems = useCallback(async (outletId: number, categoryId?: number | null) => {
    const current = asking();
    try {
      const params = new URLSearchParams({ outlet: String(outletId) });
      if (categoryId) params.set('category', String(categoryId));
      const r = await api.get(`/api/v1/pos/menu-items/available/?${params}`);
      if (current()) setMenuItems(r.data.results || r.data);
    } catch (e) { if (!current()) return; setMenuItems([]); showToast(apiErrorMessage(e, t('Failed to load the menu')), 'error'); }
  }, [asking]);

  const loadOpenOrders = useCallback(async () => {
    try {
      const r = await api.get('/api/v1/pos/orders/open/');
      setOpenOrders(r.data.results || r.data);
    } catch (e) { setOpenOrders([]); showToast(apiErrorMessage(e, t('Failed to load open orders')), 'error'); }
  }, []);

  const loadStats = useCallback(async () => {
    try {
      const r = await api.get('/api/v1/pos/dashboard/');
      setStats(r.data);
    } catch (e) { setStats(null); showToast(apiErrorMessage(e, t('Failed to load the POS dashboard')), 'error'); }
  }, []);

  // Initial load
  useEffect(() => {
    (async () => {
      setLoading(true);
      await loadOutlets();
      await loadOpenOrders();
      await loadStats();
      setLoading(false);
    })();
  }, [loadOutlets, loadOpenOrders, loadStats]);

  // When outlet changes → reload categories + items (only needed to take orders)
  useEffect(() => {
    if (selectedOutlet && canOrder) {
      loadCategories(selectedOutlet);
    }
  }, [selectedOutlet, loadCategories]);

  // When category changes → reload items
  useEffect(() => {
    if (selectedOutlet && canOrder) {
      loadMenuItems(selectedOutlet, selectedCategory);
    }
  }, [selectedOutlet, selectedCategory, loadMenuItems]);

  const addToCart = (item: MenuItem) => {
    setCart(prev => {
      const existing = prev.find(c => c.id === item.id);
      if (existing) return prev.map(c => c.id === item.id ? { ...c, quantity: c.quantity + 1 } : c);
      return [...prev, { ...item, quantity: 1 }];
    });
  };

  const updateQty = (itemId: number, qty: number) => {
    if (qty <= 0) setCart(prev => prev.filter(c => c.id !== itemId));
    else setCart(prev => prev.map(c => c.id === itemId ? { ...c, quantity: qty } : c));
  };

  const getSubtotal = () => cart.reduce((s, i) => s + parseFloat(i.price) * i.quantity, 0);

  // An emptied cart is the end of that order: the same items for the next guest are a new one
  useEffect(() => { if (cart.length === 0) clearRequestKey('order'); }, [cart.length]);

  const handlePlaceOrder = async () => {
    if (!selectedOutlet) { showToast(t('Please select an outlet'), 'error'); return; }
    if (cart.length === 0) { showToast(t('Cart is empty'), 'error'); return; }
    setSubmitting(true);
    try {
      const { data } = await sendOnce('order', (key) => api.post('/api/v1/pos/orders/', {
        idempotency_key: key,
        outlet: selectedOutlet,
        table_number: tableNumber,
        guest_name: guestName,
        room_number: roomNumber,
        covers,
        notes,
        items: cart.map(i => ({ menu_item: i.id, quantity: i.quantity })),
      }));
      showToast(data?.replayed ? t('This order was already placed: {number}', { number: data.order_number }) : t('Order placed successfully!'));
      setCart([]);
      setTableNumber(''); setGuestName(''); setRoomNumber(''); setNotes(''); setCovers(1);
      await loadOpenOrders();
      await loadStats();
    } catch (e: any) {
      showToast(sendError(e, t('Failed to place order')), 'error');
    } finally { setSubmitting(false); }
  };

  const handleCloseOrder = async (orderId: number) => {
    try {
      await api.post(`/api/v1/pos/orders/${orderId}/close/`);
      showToast(t('Order closed'));
      setSelectedOrder(null);
      await loadOpenOrders();
      await loadStats();
    } catch (e: any) { showToast(apiErrorMessage(e, t('Failed to close order')), 'error'); }
  };

  const handlePostToRoom = async (orderId: number) => {
    setPostingRoom(orderId);
    try {
      await api.post(`/api/v1/pos/orders/${orderId}/post-to-room/`);
      showToast(t('Posted to room folio'));
      setSelectedOrder(null);
      await loadOpenOrders();
      await loadStats();
    } catch (e: any) { showToast(apiErrorMessage(e, t('Failed to post to room')), 'error'); }
    finally { setPostingRoom(null); }
  };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={toast && { msg: toast.message, ok: toast.type === 'success' }} />

        <PageHeader
          icon={ShoppingCartIcon}
          title={t('Point of Sale')}
          subtitle={canOrder ? t('Take and manage orders') : t('Orders (view only)')}
          actions={<>
            {/* Outlet selector */}
            {outlets.length > 1 && (
              <select
                value={selectedOutlet ?? ''}
                onChange={e => {
                  // Each outlet sells its own menu; the server rejects a mix.
                  if (cart.length > 0 && !window.confirm(t('Switching outlet clears the current order. Continue?'))) return;
                  setCart([]);
                  setSelectedOutlet(Number(e.target.value));
                }}
                className="border border-slate-200 rounded-xl px-3 py-2.5 text-sm font-medium focus:outline-none focus:ring-2 focus:ring-brand-300 bg-white text-slate-700"
              >
                {outlets.map(o => <option key={o.id} value={o.id}>{o.name}</option>)}
              </select>
            )}
            {outlets.length === 1 && (
              <span className="text-sm font-semibold text-brand-700 bg-brand-50 px-3 py-2 rounded-xl">{outlets[0]?.name}</span>
            )}
          </>}
        />

        <Tabs<Tab>
          active={activeTab}
          onChange={setActiveTab}
          tabs={[
            ...(canOrder ? [{ key: 'order' as Tab, label: t('New Order'), icon: ShoppingCartIcon }] : []),
            { key: 'orders', label: t('Open Orders'), icon: ClockIcon, count: openOrders.length },
            { key: 'dashboard', label: t('Dashboard'), icon: CurrencyDollarIcon },
          ]}
        />

        {/* === NEW ORDER TAB === */}
        {activeTab === 'order' && canOrder && (
          <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
            {/* Left: Menu */}
            <div className="xl:col-span-2 space-y-4">
              {/* Category tabs */}
              {categories.length > 0 && (
                <div className="flex gap-2 flex-wrap">
                  <button
                    onClick={() => setSelectedCategory(null)}
                    className={`px-3 py-1.5 rounded-full text-sm font-medium transition-colors ${selectedCategory === null ? 'bg-brand-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-gray-200'}`}
                  >
                    {t('All')}
                  </button>
                  {categories.map(cat => (
                    <button
                      key={cat.id}
                      onClick={() => setSelectedCategory(cat.id)}
                      className={`px-3 py-1.5 rounded-full text-sm font-medium transition-colors ${selectedCategory === cat.id ? 'bg-brand-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-gray-200'}`}
                    >
                      {cat.name}
                    </button>
                  ))}
                </div>
              )}

              {/* Menu items grid */}
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                {loading ? (
                  Array.from({ length: 6 }).map((_, i) => (
                    <div key={i} className="h-28 bg-gray-100 rounded-xl animate-pulse" />
                  ))
                ) : menuItems.length === 0 ? (
                  <div className={`col-span-full ${cardClass}`}>
                    <EmptyState
                      icon={ShoppingCartIcon}
                      title={t('No items available')}
                      text={!selectedOutlet ? t('Select an outlet to see the menu') : undefined}
                    />
                  </div>
                ) : (
                  menuItems.map(item => (
                    <button
                      key={item.id}
                      onClick={() => addToCart(item)}
                      className="p-4 bg-white border border-slate-100 rounded-2xl shadow-sm hover:border-brand-400 hover:shadow-md transition-all text-left group"
                    >
                      <div className="font-semibold text-gray-900 text-sm leading-tight group-hover:text-brand-700">{item.name}</div>
                      {item.description && <div className="text-xs text-gray-400 mt-1 line-clamp-1">{item.description}</div>}
                      <div className="text-lg font-bold text-brand-600 mt-2">{formatMoney(item.price)}</div>
                    </button>
                  ))
                )}
              </div>
            </div>

            {/* Right: Cart + Order Details */}
            <div className="space-y-4">
              {/* Order details */}
              <div className={`${cardClass} p-5 space-y-3`}>
                <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider">{t('Order Details')}</p>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className={labelClass}>{t('Table #')}</label>
                    <input value={tableNumber} onChange={e => setTableNumber(e.target.value)}
                      placeholder={t('e.g. {example}', { example: 'T1' })} className={inputClass} />
                  </div>
                  <div>
                    <label className={labelClass}>{t('Covers')}</label>
                    <input type="number" min={1} value={covers} onChange={e => setCovers(Number(e.target.value))}
                      className={inputClass} />
                  </div>
                  <div>
                    <label className={labelClass}>{t('Guest Name')}</label>
                    <input value={guestName} onChange={e => setGuestName(e.target.value)}
                      placeholder={t('Optional')} className={inputClass} />
                  </div>
                  <div>
                    <label className={labelClass}>{t('Room #')}</label>
                    <input value={roomNumber} onChange={e => setRoomNumber(e.target.value)}
                      placeholder={t('For room charge')} className={inputClass} />
                  </div>
                </div>
                <div>
                  <label className={labelClass}>{t('Notes')}</label>
                  <input value={notes} onChange={e => setNotes(e.target.value)}
                    placeholder={t('Special instructions...')} className={inputClass} />
                </div>
              </div>

              {/* Cart */}
              <div className={`${cardClass} overflow-hidden`}>
                <div className="px-4 py-3 bg-slate-50/60 border-b border-slate-100 flex items-center justify-between">
                  <h3 className="font-semibold text-gray-800 text-sm flex items-center gap-2">
                    <ShoppingCartIcon className="h-4 w-4" />
                    {t('Cart')} {cart.length > 0 && <span className="bg-brand-600 text-white text-xs rounded-full px-1.5">{cart.reduce((s, i) => s + i.quantity, 0)}</span>}
                  </h3>
                  {cart.length > 0 && (
                    <button onClick={() => setCart([])} className="text-xs text-red-500 hover:text-red-700">{t('Clear')}</button>
                  )}
                </div>

                <div className="divide-y divide-gray-50 max-h-64 overflow-y-auto">
                  {cart.length === 0 ? (
                    <p className="text-center text-gray-400 py-8 text-sm">{t('Add items from the menu')}</p>
                  ) : cart.map(item => (
                    <div key={item.id} className="flex items-center gap-3 px-4 py-3">
                      <div className="flex-1 min-w-0">
                        <div className="text-sm font-medium text-gray-900 truncate">{item.name}</div>
                        <div className="text-xs text-gray-400">{t('{amount} each', { amount: formatMoney(item.price) })}</div>
                      </div>
                      <div className="flex items-center gap-1">
                        <button onClick={() => updateQty(item.id, item.quantity - 1)}
                          className="w-6 h-6 flex items-center justify-center rounded-full bg-gray-100 hover:bg-red-100 hover:text-red-600 transition-colors">
                          <MinusIcon className="h-3 w-3" />
                        </button>
                        <span className="w-6 text-center text-sm font-semibold">{item.quantity}</span>
                        <button onClick={() => updateQty(item.id, item.quantity + 1)}
                          className="w-6 h-6 flex items-center justify-center rounded-full bg-gray-100 hover:bg-brand-100 hover:text-brand-600 transition-colors">
                          <PlusIcon className="h-3 w-3" />
                        </button>
                      </div>
                      <div className="text-sm font-bold text-gray-900 w-16 text-right">
                        {formatMoney(parseFloat(item.price) * item.quantity)}
                      </div>
                    </div>
                  ))}
                </div>

                {cart.length > 0 && (
                  <div className="border-t border-gray-100 p-4 space-y-3">
                    <div className="flex justify-between text-sm text-gray-600">
                      <span>{t('Subtotal')}</span>
                      <span>{formatMoney(getSubtotal())}</span>
                    </div>
                    <div className="flex justify-between font-bold text-gray-900">
                      <span>{t('Est. Total')}</span>
                      <span className="text-brand-600">{formatMoney(getSubtotal())}</span>
                    </div>
                    <button
                      onClick={handlePlaceOrder}
                      disabled={submitting || !selectedOutlet}
                      className="w-full bg-brand-600 text-white py-2.5 rounded-xl font-semibold text-sm hover:bg-brand-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                      {submitting ? t('Placing Order…') : t('Place Order')}
                    </button>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {/* === OPEN ORDERS TAB === */}
        {activeTab === 'orders' && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {openOrders.length === 0 ? (
              <div className={`lg:col-span-2 ${cardClass}`}>
                <EmptyState icon={ClockIcon} title={t('No open orders')} />
              </div>
            ) : openOrders.map(order => (
              <div
                key={order.id}
                onClick={() => setSelectedOrder(selectedOrder?.id === order.id ? null : order)}
                className={`bg-white border rounded-2xl shadow-sm p-5 cursor-pointer transition-all ${selectedOrder?.id === order.id ? 'border-brand-500 ring-1 ring-brand-500 shadow-md' : 'border-slate-100 hover:border-slate-300'}`}
              >
                <div className="flex items-start justify-between">
                  <div>
                    {/* (its click reaches the card; a button for the keyboard) */}
                    <button type="button" aria-expanded={selectedOrder?.id === order.id} className="font-bold text-gray-900">{order.order_number}</button>
                    <div className="text-sm text-gray-500">{order.outlet_name}</div>
                    {order.table_number && <div className="text-xs text-gray-400 mt-0.5">{t('Table {number} · people: {covers}', { number: order.table_number, covers: order.covers })}</div>}
                    {order.guest_name && <div className="text-xs text-gray-400">{order.guest_name}</div>}
                    {order.room_number && <div className="text-xs text-brand-600">{t('Room {number}', { number: order.room_number })}</div>}
                  </div>
                  <div className="text-right">
                    <div className="text-lg font-bold text-brand-600">{formatMoney(order.total)}</div>
                    <div className="text-xs text-gray-400">{t('{count} items', { count: order.items?.length ?? 0 })}</div>
                  </div>
                </div>

                {/* Expanded actions */}
                {selectedOrder?.id === order.id && (
                  <div className="mt-4 pt-4 border-t border-gray-100 space-y-3">
                    {/* Items list */}
                    <div className="space-y-1">
                      {order.items?.map(item => (
                        <div key={item.id} className="flex justify-between text-sm">
                          <span className="text-gray-700">{item.quantity}× {item.menu_item_name}</span>
                          <span className="text-gray-500">{formatMoney(item.amount)}</span>
                        </div>
                      ))}
                    </div>
                    <div className="flex items-center justify-between text-xs text-gray-400 pt-1 border-t border-gray-50">
                      <span>{t('Tax: {amount}', { amount: formatMoney(order.tax_amount) })}</span>
                      <span>{t('Total: {amount}', { amount: formatMoney(order.total) })}</span>
                    </div>
                    {canOrder && <div className="flex gap-2 pt-1">
                      {order.room_number && !order.is_posted_to_room && billingOn && (
                        <button
                          onClick={e => { e.stopPropagation(); handlePostToRoom(order.id); }}
                          disabled={postingRoom === order.id}
                          className="flex-1 flex items-center justify-center gap-1.5 bg-emerald-600 text-white py-2 rounded-lg text-sm font-medium hover:bg-emerald-700 transition-colors disabled:opacity-50"
                        >
                          <HomeModernIcon className="h-4 w-4" />
                          {postingRoom === order.id ? t('Posting…') : t('Post to Room')}
                        </button>
                      )}
                      <button
                        onClick={e => { e.stopPropagation(); handleCloseOrder(order.id); }}
                        className="flex-1 flex items-center justify-center gap-1.5 bg-gray-700 text-white py-2 rounded-lg text-sm font-medium hover:bg-gray-900 transition-colors"
                      >
                        <CheckCircleIcon className="h-4 w-4" />
                        {t('Close Order')}
                      </button>
                    </div>}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {/* === DASHBOARD TAB === */}
        {activeTab === 'dashboard' && (
          <div className="space-y-6">
            {stats ? (
              <>
                {/* Stat cards */}
                <StatGrid>
                  <StatCard label={t('Open Orders')} value={stats.open_orders} tone="amber" />
                  <StatCard label={t('Orders Today')} value={stats.orders_today} tone="brand" />
                  <StatCard label={t("Today's Revenue")} value={formatMoney(stats.revenue_today)} tone="green" />
                  <StatCard label={t('Covers Today')} value={stats.covers_today} tone="violet" />
                </StatGrid>

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                  {/* Avg check */}
                  <div className={`${cardClass} p-5`}>
                    <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">{t('Avg Check Size')}</p>
                    <div className="text-4xl font-bold text-brand-600">{formatMoney(stats.avg_check_size)}</div>
                    <div className="text-sm text-slate-400 mt-1">{t('per order today')}</div>
                  </div>

                  {/* Top items */}
                  <div className={`${cardClass} p-5`}>
                    <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">{t('Top Selling Today')}</p>
                    {stats.top_selling_items.length === 0 ? (
                      <p className="text-sm text-gray-400">{t('No sales yet today')}</p>
                    ) : (
                      <div className="space-y-2">
                        {stats.top_selling_items.map((item, i) => (
                          <div key={item.name} className="flex items-center justify-between text-sm">
                            <div className="flex items-center gap-2">
                              <span className="text-xs font-bold text-gray-400 w-4">#{i + 1}</span>
                              <span className="text-gray-700 font-medium">{item.name}</span>
                            </div>
                            <div className="flex items-center gap-3">
                              <span className="text-gray-500">{t('{count} sold', { count: item.quantity })}</span>
                              <span className="font-semibold text-emerald-600">{formatMoney(item.amount)}</span>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </>
            ) : (
              <div className={cardClass}>
                <EmptyState icon={CurrencyDollarIcon} title={t('Could not load dashboard stats')} />
              </div>
            )}
          </div>
        )}
      </div>
    </Layout>
  );
}
