import React, { useEffect, useState } from 'react';
import {
  ShoppingBag, MapPin, User, ChevronRight, Loader,
  Plus, Trash2, CheckCircle2, AlertCircle, Pencil, X, FileText, Truck, CreditCard
} from 'lucide-react';
import api from '../api/axios';
import Seo from '../components/seo/Seo';
import ReturnAction from '../components/shared/ReturnAction';

const TAB_ORDERS  = 'orders';
const TAB_ADDRESS = 'addresses';
const TAB_ACCOUNT = 'account';

const EMPTY_ADDRESS = {
  address_line_1: '', address_line_2: '', city: '', state: '',
  pincode: '', contact_phone: '', contact_email: '',
  is_default_shipping: false, is_default_billing: false,
};

/** Flatten a DRF error body into one readable line. */
const fieldErrors = (err) => {
  const data = err.response?.data;
  if (!data) return '';
  if (typeof data === 'string') return data;
  if (data.detail) return data.detail;
  return Object.entries(data)
    .map(([field, msgs]) => `${field.replace(/_/g, ' ')}: ${[].concat(msgs).join(' ')}`)
    .join(' • ');
};

const STATUS_COLORS = {
  pending_verification: 'text-orange-600 bg-orange-50 border-orange-200 dark:text-orange-400 dark:bg-orange-400/10 dark:border-orange-400/20',
  pending:    'text-yellow-600 bg-yellow-50 border-yellow-200 dark:text-yellow-400 dark:bg-yellow-400/10 dark:border-yellow-400/20',
  approved:   'text-blue-600   bg-blue-50   border-blue-200   dark:text-blue-400   dark:bg-blue-400/10   dark:border-blue-400/20',
  confirmed:  'text-blue-600   bg-blue-50   border-blue-200   dark:text-blue-400   dark:bg-blue-400/10   dark:border-blue-400/20',
  processing: 'text-blue-600   bg-blue-50   border-blue-200   dark:text-blue-400   dark:bg-blue-400/10   dark:border-blue-400/20',
  shipped:    'text-purple-600 bg-purple-50 border-purple-200 dark:text-purple-400 dark:bg-purple-400/10 dark:border-purple-400/20',
  delivered:  'text-green-600  bg-green-50  border-green-200  dark:text-green-400  dark:bg-green-400/10  dark:border-green-400/20',
  cancelled:  'text-red-600    bg-red-50    border-red-200    dark:text-red-400    dark:bg-red-400/10    dark:border-red-400/20',
};

const Dashboard = () => {
  const [activeTab, setActiveTab] = useState(TAB_ORDERS);
  const tabs = [
    { id: TAB_ORDERS,  label: 'Past Orders',    icon: ShoppingBag },
    { id: TAB_ADDRESS, label: 'Addresses',       icon: MapPin      },
    { id: TAB_ACCOUNT, label: 'Account Details', icon: User        },
  ];

  return (
    <div className="bg-gray-50 dark:bg-zinc-950 min-h-screen p-6 lg:p-12">
      <Seo
        title="My Dashboard"
        description="Manage your Pronoun Jeans wholesale account: past orders, delivery addresses and account details."
        canonical="/dashboard"
        noindex
      />
      <div className="max-w-6xl mx-auto">
        <h1 className="text-gray-900 dark:text-zinc-100 text-3xl font-bold mb-8">My Dashboard</h1>
        <div className="flex flex-col lg:flex-row gap-8">
          <aside className="lg:w-60 shrink-0">
            <nav className="bg-white dark:bg-zinc-900 rounded-2xl border border-gray-200 dark:border-white/5 overflow-hidden shadow-sm">
              {tabs.map((tab) => {
                const Icon = tab.icon;
                const active = activeTab === tab.id;
                return (
                  <button key={tab.id} onClick={() => setActiveTab(tab.id)}
                    className={`w-full flex items-center justify-between gap-3 px-5 py-4 text-sm font-semibold transition-colors border-b border-gray-100 dark:border-white/5 last:border-0
                      ${active ? 'bg-red-50 dark:bg-accent/10 text-accent' : 'text-gray-500 dark:text-zinc-400 hover:text-gray-900 dark:hover:text-white hover:bg-gray-50 dark:hover:bg-white/5'}`}>
                    <span className="flex items-center gap-3"><Icon className="w-4 h-4" />{tab.label}</span>
                    {active && <ChevronRight className="w-4 h-4" />}
                  </button>
                );
              })}
            </nav>
          </aside>
          <main className="flex-1 min-w-0">
            {activeTab === TAB_ORDERS  && <PastOrders />}
            {activeTab === TAB_ADDRESS && <Addresses />}
            {activeTab === TAB_ACCOUNT && <AccountDetails />}
          </main>
        </div>
      </div>
    </div>
  );
};

const PastOrders = () => {
  const [orders, setOrders]           = useState([]);
  const [loading, setLoading]         = useState(true);
  const [downloadingId, setDownloadingId] = useState(null);

  useEffect(() => {
    api.get('orders/history/')
      .then(res => setOrders(res.data))
      .catch(err => console.error(err))
      .finally(() => setLoading(false));
  }, []);

  const handleDownload = async (orderId) => {
    setDownloadingId(orderId);
    try {
      const res = await api.get(`orders/${orderId}/invoice/`, { responseType: 'blob' });
      const url = URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }));
      const a   = document.createElement('a');
      a.href     = url;
      a.download = `pronoun-invoice-${String(orderId).padStart(5, '0')}.pdf`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch {
      // silent — network errors are handled globally
    } finally {
      setDownloadingId(null);
    }
  };

  if (loading) return <Spinner />;
  if (orders.length === 0) return <Empty icon={ShoppingBag} message="You haven't placed any orders yet." />;

  return (
    <div className="bg-white dark:bg-zinc-900 rounded-2xl border border-gray-200 dark:border-white/5 overflow-hidden shadow-sm">
      <div className="p-6 border-b border-gray-100 dark:border-white/5">
        <h2 className="text-gray-900 dark:text-zinc-100 text-xl font-bold">Past Orders</h2>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-gray-500 dark:text-zinc-400 text-xs uppercase tracking-widest border-b border-gray-100 dark:border-white/5 bg-gray-50 dark:bg-zinc-800/50">
              <th className="text-left px-6 py-4">Order ID</th>
              <th className="text-left px-6 py-4">Date</th>
              <th className="text-left px-6 py-4">Items</th>
              <th className="text-left px-6 py-4">Total</th>
              <th className="text-left px-6 py-4">Status</th>
              <th className="text-left px-6 py-4">Invoice</th>
              <th className="text-left px-6 py-4">Return</th>
            </tr>
          </thead>
          <tbody>
            {orders.map((order, idx) => {
              const totalQty    = order.items?.reduce((s, i) => s + i.quantity, 0) ?? 0;
              const statusClass = STATUS_COLORS[order.status?.toLowerCase()] || STATUS_COLORS.pending;
              return (
                <tr key={order.id} className={`border-b border-gray-100 dark:border-white/5 ${idx % 2 === 0 ? 'bg-gray-50/50 dark:bg-white/[0.02]' : 'bg-white dark:bg-transparent'}`}>
                  <td className="px-6 py-4 text-accent font-mono font-bold">#{order.id}</td>
                  <td className="px-6 py-4 text-gray-600 dark:text-zinc-300">
                    {new Date(order.created_at).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' })}
                  </td>
                  <td className="px-6 py-4 text-gray-600 dark:text-zinc-300">{totalQty} units</td>
                  <td className="px-6 py-4">
                    <p className="text-gray-900 dark:text-zinc-100 font-bold">₹{parseFloat(order.grand_total).toFixed(2)}</p>
                    {parseFloat(order.balance_due || 0) > 0 && (
                      <p className="text-orange-600 dark:text-orange-400 text-xs font-semibold mt-0.5">
                        Balance: ₹{parseFloat(order.balance_due).toFixed(2)}
                      </p>
                    )}
                  </td>
                  <td className="px-6 py-4">
                    <span className={`text-xs font-bold px-3 py-1 rounded-full border ${statusClass}`}>
                      {order.status?.replace(/_/g, ' ')}
                    </span>
                  </td>
                  <td className="px-6 py-4">
                    <button
                      onClick={() => handleDownload(order.id)}
                      disabled={downloadingId === order.id}
                      className="flex items-center gap-1.5 text-xs text-gray-500 dark:text-zinc-400 hover:text-accent border border-gray-200 dark:border-white/10 hover:border-accent/40 disabled:opacity-50 disabled:cursor-not-allowed px-3 py-1.5 rounded-lg transition-colors font-semibold">
                      {downloadingId === order.id
                        ? <><Loader className="animate-spin w-3.5 h-3.5" /> Generating…</>
                        : <><FileText className="w-3.5 h-3.5" /> Download</>}
                    </button>
                  </td>
                  <td className="px-6 py-4">
                    <ReturnAction order={order} compact />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
};

const Addresses = () => {
  const [addresses, setAddresses]   = useState([]);
  const [loading, setLoading]       = useState(true);
  const [showForm, setShowForm]     = useState(false);
  const [editTarget, setEditTarget] = useState(null);
  const [form, setForm]             = useState(EMPTY_ADDRESS);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError]           = useState('');

  const fetchAddresses = () => {
    api.get('accounts/addresses/')
      .then(res => setAddresses(res.data))
      .catch(err => console.error(err))
      .finally(() => setLoading(false));
  };
  useEffect(() => { fetchAddresses(); }, []);

  const openAdd  = () => { setEditTarget(null); setForm(EMPTY_ADDRESS); setError(''); setShowForm(true); };
  const openEdit = (addr) => {
    setEditTarget(addr.id);
    setForm({ address_line_1: addr.address_line_1, address_line_2: addr.address_line_2 || '', city: addr.city, state: addr.state, pincode: addr.pincode, contact_phone: addr.contact_phone || '', contact_email: addr.contact_email || '', is_default_shipping: addr.is_default_shipping, is_default_billing: addr.is_default_billing });
    setError(''); setShowForm(true);
  };
  const handleDelete = async (id) => {
    if (!window.confirm('Delete this address? This cannot be undone.')) return;
    await api.delete(`accounts/addresses/${id}/`);
    fetchAddresses();
  };
  const handleSubmit = async () => {
    setError('');
    if (!form.address_line_1 || !form.city || !form.state || !form.pincode
        || !(form.contact_phone || '').trim() || !(form.contact_email || '').trim()) { setError('Please fill in all required fields.'); return; }
    setSubmitting(true);
    try {
      if (editTarget) { await api.put(`accounts/addresses/${editTarget}/`, form); }
      else { await api.post('accounts/addresses/', form); }
      setShowForm(false); fetchAddresses();
    } catch (err) { setError(fieldErrors(err) || 'Failed to save address.'); }
    finally { setSubmitting(false); }
  };

  if (loading) return <Spinner />;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between mb-2">
        <h2 className="text-gray-900 dark:text-zinc-100 text-xl font-bold">Addresses</h2>
        <button onClick={openAdd} className="flex items-center gap-2 bg-accent hover:bg-red-700 text-white text-sm font-bold px-4 py-2 rounded-xl transition-colors">
          <Plus className="w-4 h-4" /> Add New
        </button>
      </div>

      {showForm && (
        <div className="bg-white dark:bg-zinc-900 rounded-2xl border border-accent/30 p-6 space-y-4 shadow-sm">
          <div className="flex items-center justify-between">
            <h3 className="text-gray-900 dark:text-zinc-100 font-bold">{editTarget ? 'Edit Address' : 'New Address'}</h3>
            <button onClick={() => setShowForm(false)}><X className="w-4 h-4 text-gray-400 hover:text-gray-700 dark:hover:text-white" /></button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <FormInput label="Address Line 1 *" value={form.address_line_1} onChange={v => setForm(p => ({ ...p, address_line_1: v }))} />
            <FormInput label="Address Line 2"   value={form.address_line_2} onChange={v => setForm(p => ({ ...p, address_line_2: v }))} />
            <FormInput label="City *"           value={form.city}           onChange={v => setForm(p => ({ ...p, city: v }))} />
            <FormInput label="State *"          value={form.state}          onChange={v => setForm(p => ({ ...p, state: v }))} />
            <FormInput label="Pincode *"        value={form.pincode}        onChange={v => setForm(p => ({ ...p, pincode: v }))} />
            {/* Required. Wholesale deliveries often go to a warehouse with its
                own manager and number while the invoice goes to the office, so
                the account's details are the wrong ones to assume. */}
            <FormInput label="Contact Phone *"  value={form.contact_phone}  onChange={v => setForm(p => ({ ...p, contact_phone: v }))}
                       type="tel"   placeholder="Who the courier should call" />
            <FormInput label="Contact Email *"  value={form.contact_email}  onChange={v => setForm(p => ({ ...p, contact_email: v }))}
                       type="email" placeholder="Where paperwork for this address goes" />
          </div>
          <div className="flex flex-col sm:flex-row gap-4">
            <label className="flex items-center gap-2 text-gray-600 dark:text-zinc-300 text-sm cursor-pointer">
              <input type="checkbox" checked={form.is_default_shipping} onChange={e => setForm(p => ({ ...p, is_default_shipping: e.target.checked }))} className="accent-accent" />
              <Truck className="w-3.5 h-3.5 text-accent" /> Default Shipping
            </label>
            <label className="flex items-center gap-2 text-gray-600 dark:text-zinc-300 text-sm cursor-pointer">
              <input type="checkbox" checked={form.is_default_billing} onChange={e => setForm(p => ({ ...p, is_default_billing: e.target.checked }))} className="accent-accent" />
              <CreditCard className="w-3.5 h-3.5 text-accent" /> Default Billing
            </label>
          </div>
          {error && <div className="flex items-center gap-2 text-red-600 dark:text-red-400 text-sm"><AlertCircle className="w-4 h-4" />{error}</div>}
          <button onClick={handleSubmit} disabled={submitting}
            className="flex items-center gap-2 bg-accent hover:bg-red-700 disabled:opacity-50 text-white font-bold px-6 py-2.5 rounded-xl transition-colors text-sm">
            {submitting ? <Loader className="animate-spin w-4 h-4" /> : <CheckCircle2 className="w-4 h-4" />}
            {submitting ? 'Saving...' : 'Save Address'}
          </button>
        </div>
      )}

      {addresses.length === 0 && !showForm ? (
        <Empty icon={MapPin} message="No addresses saved yet." />
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {addresses.map((addr) => (
            <div key={addr.id} className={`bg-white dark:bg-zinc-900 rounded-2xl border p-5 relative shadow-sm ${addr.is_default_shipping || addr.is_default_billing ? 'border-accent/40' : 'border-gray-200 dark:border-white/5'}`}>
              <div className="absolute top-3 right-3 flex flex-col items-end gap-1">
                {addr.is_default_shipping && <span className="flex items-center gap-1 text-accent text-xs font-bold"><Truck className="w-3 h-3" /> Shipping</span>}
                {addr.is_default_billing  && <span className="flex items-center gap-1 text-red-500 text-xs font-bold"><CreditCard className="w-3 h-3" /> Billing</span>}
              </div>
              <p className="text-gray-900 dark:text-zinc-100 font-semibold text-sm pr-20">{addr.address_line_1}</p>
              {addr.address_line_2 && <p className="text-gray-500 dark:text-zinc-400 text-sm">{addr.address_line_2}</p>}
              <p className="text-gray-500 dark:text-zinc-400 text-sm">{addr.city}, {addr.state} — {addr.pincode}</p>
              {/* effective_*, so the card shows the contact that would actually
                  be used rather than blanking when the address has none. */}
              {(addr.effective_phone || addr.effective_email) && (
                <p className="text-gray-400 dark:text-zinc-500 text-xs mt-1.5">
                  {[addr.effective_phone, addr.effective_email].filter(Boolean).join(' · ')}
                </p>
              )}
              <div className="flex items-center gap-3 mt-4">
                <button onClick={() => openEdit(addr)} className="flex items-center gap-1 text-xs text-gray-500 hover:text-gray-900 dark:text-zinc-400 dark:hover:text-white transition-colors font-semibold">
                  <Pencil className="w-3 h-3" /> Edit
                </button>
                <button onClick={() => handleDelete(addr.id)} className="flex items-center gap-1 text-xs text-red-500 hover:text-red-700 transition-colors font-semibold">
                  <Trash2 className="w-3 h-3" /> Delete
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

const AccountDetails = () => {
  const [form, setForm]                   = useState({ company_name: '', gst_number: '', phone_number: '', email: '' });
  const [loading, setLoading]             = useState(true);
  const [submitting, setSubmitting]       = useState(false);
  const [success, setSuccess]             = useState(false);
  const [error, setError]                 = useState('');
  const [agentCanOrder, setAgentCanOrder] = useState(false);
  const [hasAssignedAgent, setHasAssignedAgent] = useState(false);
  const [togglingOOBO, setTogglingOOBO]   = useState(false);
  const [ooboError, setOoboError]         = useState('');

  useEffect(() => {
    Promise.all([
      api.get('accounts/profile/'),
      api.get('accounts/agent-can-order/').catch(() => null),
    ]).then(([profileRes, ooboRes]) => {
      setForm(profileRes.data);
      if (ooboRes) {
        setAgentCanOrder(ooboRes.data.agent_can_order ?? false);
        setHasAssignedAgent(!!ooboRes.data.assigned_agent);
      }
    }).catch(err => console.error(err))
      .finally(() => setLoading(false));
  }, []);

  const handleToggleOOBO = async () => {
    const newVal = !agentCanOrder;
    setTogglingOOBO(true);
    setOoboError('');
    try {
      const res = await api.patch('accounts/agent-can-order/', { agent_can_order: newVal });
      setAgentCanOrder(res.data.agent_can_order);
    } catch (err) {
      setOoboError(err.response?.data?.error || 'Failed to update setting.');
    } finally {
      setTogglingOOBO(false);
    }
  };

  const handleSave = async () => {
    setError(''); setSuccess(false); setSubmitting(true);
    try {
      await api.put('accounts/profile/', { company_name: form.company_name, gst_number: form.gst_number, phone_number: form.phone_number });
      setSuccess(true);
    } catch (err) { setError(err.response?.data?.detail || 'Failed to save changes.'); }
    finally { setSubmitting(false); }
  };

  if (loading) return <Spinner />;

  return (
    <div className="bg-white dark:bg-zinc-900 rounded-2xl border border-gray-200 dark:border-white/5 p-6 shadow-sm">
      <h2 className="text-gray-900 dark:text-zinc-100 text-xl font-bold mb-6">Account Details</h2>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
        <div className="sm:col-span-2">
          <label className="text-gray-500 dark:text-zinc-400 text-xs font-bold uppercase tracking-widest block mb-1.5">Email</label>
          <input value={form.email || ''} disabled
            className="w-full bg-gray-50 dark:bg-zinc-800 border border-gray-200 dark:border-white/10 text-gray-400 dark:text-zinc-500 rounded-xl px-4 py-3 text-sm cursor-not-allowed" />
        </div>
        <FormInput label="Company Name" value={form.company_name || ''} onChange={v => setForm(p => ({ ...p, company_name: v }))} />
        <FormInput label="Phone Number" value={form.phone_number  || ''} onChange={v => setForm(p => ({ ...p, phone_number: v }))} />
        <div className="sm:col-span-2">
          <FormInput label="GST Number" value={form.gst_number || ''} onChange={v => setForm(p => ({ ...p, gst_number: v }))} />
        </div>
        {form.is_verified_b2b && (
          <div className="sm:col-span-2 flex items-center gap-2 text-green-600 dark:text-green-400 text-sm font-semibold">
            <CheckCircle2 className="w-4 h-4" /> Verified B2B Account
          </div>
        )}

        {form.is_verified_b2b && hasAssignedAgent && (
          <div className="sm:col-span-2 space-y-2">
            <div className="flex items-start justify-between gap-4 bg-gray-50 dark:bg-zinc-800/50 border border-gray-200 dark:border-white/10 rounded-xl p-4">
              <div>
                <p className="text-gray-900 dark:text-zinc-100 text-sm font-semibold">Allow Agent to Order on My Behalf</p>
                <p className="text-gray-500 dark:text-zinc-400 text-xs mt-0.5">Your assigned sales agent will be able to place orders directly from your account.</p>
              </div>
              <button
                type="button"
                onClick={handleToggleOOBO}
                disabled={togglingOOBO}
                className={`relative shrink-0 w-11 h-6 rounded-full transition-colors duration-200 focus:outline-none disabled:opacity-60 ${agentCanOrder ? 'bg-accent' : 'bg-gray-300 dark:bg-zinc-600'}`}
              >
                <span className={`absolute top-0.5 left-0.5 w-5 h-5 bg-white rounded-full shadow transition-transform duration-200 ${agentCanOrder ? 'translate-x-5' : 'translate-x-0'}`} />
              </button>
            </div>
            {ooboError && (
              <div className="flex items-center gap-2 text-red-600 dark:text-red-400 text-xs font-semibold">
                <AlertCircle className="w-3.5 h-3.5" />{ooboError}
              </div>
            )}
          </div>
        )}
      </div>
      <div className="mt-6 flex items-center gap-4">
        <button onClick={handleSave} disabled={submitting}
          className="flex items-center gap-2 bg-accent hover:bg-red-700 disabled:opacity-50 text-white font-bold px-6 py-2.5 rounded-xl transition-colors text-sm">
          {submitting && <Loader className="animate-spin w-4 h-4" />}
          {submitting ? 'Saving...' : 'Save Changes'}
        </button>
        {success && <span className="flex items-center gap-1.5 text-green-600 dark:text-green-400 text-sm font-semibold"><CheckCircle2 className="w-4 h-4" />Changes saved!</span>}
        {error   && <span className="flex items-center gap-1.5 text-red-600 dark:text-red-400 text-sm font-semibold"><AlertCircle className="w-4 h-4" />{error}</span>}
      </div>
    </div>
  );
};

const FormInput = ({ label, value, onChange, disabled = false, type = 'text', placeholder }) => (
  <div>
    <label className="text-gray-500 dark:text-zinc-400 text-xs font-bold uppercase tracking-widest block mb-1.5">{label}</label>
    {/* type drives the phone/email keypad on mobile — a buyer entering a
        delivery number on a phone should not be hunting for digits. */}
    <input value={value} onChange={e => onChange(e.target.value)} disabled={disabled}
      type={type} placeholder={placeholder}
      className="w-full bg-gray-50 dark:bg-zinc-800 border border-gray-200 dark:border-white/10 text-gray-900 dark:text-zinc-100 rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-accent transition-colors disabled:opacity-50 disabled:cursor-not-allowed" />
  </div>
);

const Spinner = () => (
  <div className="flex items-center justify-center py-20">
    <Loader className="animate-spin text-accent w-8 h-8" />
  </div>
);

const Empty = ({ icon: Icon, message }) => (
  <div className="text-center py-20">
    <Icon className="text-gray-300 dark:text-zinc-700 w-14 h-14 mx-auto mb-4" />
    <p className="text-gray-500 dark:text-zinc-400">{message}</p>
  </div>
);

export default Dashboard;