import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  Loader, PackageX, ShieldAlert, Clock, Video, Upload, X, CheckCircle2,
  AlertCircle, ArrowLeft, Camera, Info, FileVideo,
} from 'lucide-react';
import api from '../api/axios';
import Seo from '../components/seo/Seo';
import { formatApiError } from '../utils/apiErrors';
import { compressImage } from '../utils/imageCompression';
import { mobileFieldError, normaliseIndianMobile } from '../utils/indianMobile';
import {
  WINDOW_LABEL, formatDate, formatDateTime, timeLeftLabel, isClosingSoon,
  claimStatusClass,
} from '../utils/returnWindow';

const MB = 1024 * 1024;

// What the Refund Policy's "Mandatory Parcel Opening Video" clause asks for,
// shown where the buyer is about to record or attach it rather than only on
// the policy page — a claim rejected for a cut in the video is a claim that
// could have been recorded properly the first time.
const VIDEO_RULES = [
  'Record while opening the original sealed parcel.',
  'Show the courier label and the parcel condition at the start.',
  'Record continuously — no cuts, pauses or editing.',
  'Show the damage, or the difference from what you ordered, clearly.',
];

const Card = ({ children, className = '' }) => (
  <div className={`bg-white dark:bg-zinc-900 border border-gray-200 dark:border-white/5 rounded-2xl shadow-sm ${className}`}>
    {children}
  </div>
);

const SectionTitle = ({ step, title, hint }) => (
  <div className="mb-4">
    <div className="flex items-center gap-2.5">
      <span className="shrink-0 w-6 h-6 rounded-full bg-accent/10 text-accent text-xs font-black flex items-center justify-center">
        {step}
      </span>
      <h2 className="text-gray-900 dark:text-zinc-100 font-bold">{title}</h2>
    </div>
    {hint && <p className="text-gray-500 dark:text-zinc-400 text-xs mt-1.5 ml-9">{hint}</p>}
  </div>
);

const FieldError = ({ children }) => (
  children ? (
    <p className="flex items-start gap-1.5 text-red-600 dark:text-red-400 text-xs font-semibold mt-2">
      <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-px" /> {children}
    </p>
  ) : null
);

const itemLabel = (item) => item.variation?.product_name ?? 'Item';

const itemMeta = (item) => [
  item.variation?.sku,
  item.variation?.size,
  item.variation?.color_name,
].filter(Boolean).join(' · ');

/* ── States where no form is shown ──────────────────────────────────────── */

const Blocked = ({ icon: Icon, tone, title, children }) => (
  <Card className="p-8 text-center">
    <div className={`w-14 h-14 rounded-full mx-auto flex items-center justify-center ${tone}`}>
      <Icon className="w-7 h-7" />
    </div>
    <h2 className="text-gray-900 dark:text-zinc-100 text-xl font-bold mt-4">{title}</h2>
    <div className="text-gray-500 dark:text-zinc-400 text-sm mt-2 leading-relaxed max-w-md mx-auto">
      {children}
    </div>
  </Card>
);

const ContactLine = () => (
  <p className="mt-4 text-xs text-gray-500 dark:text-zinc-400">
    Write to{' '}
    <a href="mailto:pronounjeans@gmail.com" className="text-accent font-semibold hover:underline">
      pronounjeans@gmail.com
    </a>{' '}
    quoting your order number, or read the{' '}
    <Link to="/refund-policy" className="text-accent font-semibold hover:underline">
      Refund, Return, Exchange &amp; Cancellation Policy
    </Link>.
  </p>
);

const ExistingClaim = ({ claim, order }) => (
  <Card className="overflow-hidden">
    <div className="px-6 py-5 border-b border-gray-100 dark:border-white/5 flex items-start justify-between gap-4 flex-wrap">
      <div>
        <p className="text-gray-400 dark:text-zinc-500 text-xs font-semibold uppercase tracking-widest">
          Claim on order #{order.id}
        </p>
        <h2 className="text-gray-900 dark:text-zinc-100 text-xl font-bold mt-1">{claim.reason_display}</h2>
        <p className="text-gray-500 dark:text-zinc-400 text-xs mt-1">
          Filed {formatDateTime(claim.created_at)}
        </p>
      </div>
      <span className={`text-xs font-bold px-3 py-1.5 rounded-full border ${claimStatusClass(claim.status)}`}>
        {claim.status_display}
      </span>
    </div>

    {claim.resolution_note && (
      <div className="px-6 py-4 bg-blue-50/60 dark:bg-blue-500/5 border-b border-blue-100 dark:border-blue-500/10">
        <p className="text-blue-900 dark:text-blue-300 text-xs font-bold uppercase tracking-wide mb-1">
          Update from our team
        </p>
        <p className="text-blue-800 dark:text-blue-200 text-sm leading-relaxed">{claim.resolution_note}</p>
      </div>
    )}

    <div className="px-6 py-5 space-y-5">
      <div>
        <p className="text-gray-400 dark:text-zinc-500 text-xs font-semibold uppercase tracking-widest mb-2">
          What you reported
        </p>
        <p className="text-gray-700 dark:text-zinc-300 text-sm leading-relaxed whitespace-pre-line">{claim.details}</p>
      </div>

      <div>
        <p className="text-gray-400 dark:text-zinc-500 text-xs font-semibold uppercase tracking-widest mb-2">
          Items claimed
        </p>
        <ul className="space-y-1.5">
          {claim.items.map(line => (
            <li key={line.id} className="text-sm text-gray-700 dark:text-zinc-300">
              <span className="font-semibold">{line.variation?.product_name ?? 'Item'}</span>
              <span className="text-gray-400 dark:text-zinc-500"> — {line.quantity} of {line.ordered_qty} pc</span>
            </li>
          ))}
        </ul>
      </div>

      <div>
        <p className="text-gray-400 dark:text-zinc-500 text-xs font-semibold uppercase tracking-widest mb-2">
          Evidence on file
        </p>
        <div className="flex flex-wrap gap-2">
          {claim.unboxing_video && (
            <a href={claim.unboxing_video} target="_blank" rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-accent border border-accent/30 hover:bg-accent/5 px-3 py-1.5 rounded-lg transition-colors">
              <FileVideo className="w-3.5 h-3.5" /> Parcel-opening video
            </a>
          )}
          {claim.unboxing_video_url && (
            <a href={claim.unboxing_video_url} target="_blank" rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-accent border border-accent/30 hover:bg-accent/5 px-3 py-1.5 rounded-lg transition-colors">
              <Video className="w-3.5 h-3.5" /> Video link
            </a>
          )}
          {claim.photos?.map((photo, i) => (
            <a key={photo.id} href={photo.image} target="_blank" rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-gray-600 dark:text-zinc-300 border border-gray-200 dark:border-white/10 hover:border-accent/40 px-3 py-1.5 rounded-lg transition-colors">
              <Camera className="w-3.5 h-3.5" /> Photo {i + 1}
            </a>
          ))}
        </div>
      </div>
    </div>

    <div className="px-6 py-4 bg-amber-50 dark:bg-amber-400/5 border-t border-amber-100 dark:border-amber-400/10">
      <p className="text-amber-800 dark:text-amber-300 text-xs leading-relaxed">
        <strong>Please hold on to everything.</strong> Keep the goods unused and unwashed, with their
        original packaging, labels and invoice, until this claim is closed — and do not dispatch
        anything back to us until our team sends you return instructions.
      </p>
    </div>
  </Card>
);

/* ── The form ───────────────────────────────────────────────────────────── */

const ReturnRequest = () => {
  const { orderId } = useParams();
  const navigate    = useNavigate();

  const [loading, setLoading]   = useState(true);
  const [loadError, setLoadErr] = useState('');
  const [data, setData]         = useState(null);

  // Form state
  const [selected, setSelected]   = useState({});     // orderItemId -> qty
  const [reason, setReason]       = useState('');
  const [details, setDetails]     = useState('');
  const [phone, setPhone]         = useState('');
  const [videoFile, setVideoFile] = useState(null);
  const [videoUrl, setVideoUrl]   = useState('');
  const [photos, setPhotos]       = useState([]);
  const [unused, setUnused]       = useState(false);
  const [packaging, setPackaging] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [errors, setErrors]         = useState({});
  const [formError, setFormError]   = useState('');

  const load = useCallback(() => {
    setLoading(true);
    api.get(`orders/orders/${orderId}/return/`)
      .then(res => { setData(res.data); setLoadErr(''); })
      .catch(err => setLoadErr(
        err.response?.status === 404
          ? 'We could not find that order on your account.'
          : formatApiError(err.response?.data, 'Could not load this order.'),
      ))
      .finally(() => setLoading(false));
  }, [orderId]);

  useEffect(() => { load(); }, [load]);

  // Prefill the callback number from the shipping address, which is the one
  // the buyer gave for this delivery. Deliberately not keyed on `phone`: this
  // seeds the field once and must never overwrite what the buyer then types.
  useEffect(() => {
    const fromAddress = data?.order?.shipping_address?.contact_phone;
    if (fromAddress) setPhone(prev => prev || fromAddress);
  }, [data]);

  const order     = data?.order;
  const claim     = data?.return_request;
  const maxPhotos = data?.max_photos ?? 6;
  const maxVideo  = data?.max_video_bytes ?? 64 * MB;
  const maxVideoMb = Math.round(maxVideo / MB);

  const selectedLines = useMemo(
    () => Object.entries(selected)
      .filter(([, qty]) => qty > 0)
      .map(([id, qty]) => ({ order_item: Number(id), quantity: qty })),
    [selected],
  );

  // One blob URL per picked photo, revoked when the list changes. Calling
  // createObjectURL inline in the markup would mint a fresh URL on every
  // keystroke in the form and never release any of them.
  const photoPreviews = useMemo(() => photos.map(p => URL.createObjectURL(p)), [photos]);
  useEffect(
    () => () => photoPreviews.forEach(url => URL.revokeObjectURL(url)),
    [photoPreviews],
  );

  const toggleItem = (item) => {
    setSelected(prev => {
      const next = { ...prev };
      if (next[item.id]) delete next[item.id];
      else next[item.id] = item.quantity;   // default to the whole line
      return next;
    });
  };

  const setQty = (item, raw) => {
    const qty = Math.max(1, Math.min(item.quantity, parseInt(raw, 10) || 1));
    setSelected(prev => ({ ...prev, [item.id]: qty }));
  };

  const pickVideo = (file) => {
    if (!file) return;
    if (file.size > maxVideo) {
      setErrors(e => ({
        ...e,
        unboxing_video: `That file is ${(file.size / MB).toFixed(0)} MB. The upload limit is `
          + `${maxVideoMb} MB — trim the clip, or paste a share link to it below instead.`,
      }));
      return;
    }
    setErrors(e => ({ ...e, unboxing_video: '' }));
    setVideoFile(file);
  };

  const pickPhotos = async (files) => {
    const room = maxPhotos - photos.length;
    if (room <= 0) return;
    // Re-encoded in the browser, same as the admin uploader: a buyer on a
    // phone connection should not be pushing 8 MB stills one at a time.
    const prepared = await Promise.all(
      Array.from(files).slice(0, room).map(async (file) => {
        try { return await compressImage(file); } catch { return file; }
      }),
    );
    setPhotos(prev => [...prev, ...prepared]);
  };

  const validate = () => {
    const next = {};
    if (!selectedLines.length) next.items = 'Choose at least one item from this order.';
    if (!reason) next.reason = 'Tell us which of the two eligible cases applies.';
    if (details.trim().length < 20) {
      next.details = 'Please describe the problem in at least 20 characters.';
    }
    if (!videoFile && !videoUrl.trim()) {
      next.unboxing_video = 'The parcel-opening video is compulsory. Upload it, or paste a link to it.';
    }
    const phoneError = mobileFieldError(phone, { required: true });
    if (phoneError) next.contact_phone = phoneError;
    if (!unused) next.goods_unused_confirmed = 'Please confirm this before submitting.';
    if (!packaging) next.packaging_kept_confirmed = 'Please confirm this before submitting.';
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const submit = async (e) => {
    e.preventDefault();
    setFormError('');
    if (!validate()) {
      setFormError('Please fix the highlighted fields.');
      return;
    }

    const body = new FormData();
    body.append('reason', reason);
    body.append('details', details.trim());
    body.append('contact_phone', normaliseIndianMobile(phone));
    body.append('goods_unused_confirmed', 'true');
    body.append('packaging_kept_confirmed', 'true');
    body.append('items', JSON.stringify(selectedLines));
    if (videoUrl.trim()) body.append('unboxing_video_url', videoUrl.trim());
    if (videoFile) body.append('unboxing_video', videoFile);
    photos.forEach(photo => body.append('photos', photo));

    setSubmitting(true);
    try {
      await api.post(`orders/orders/${orderId}/return/`, body, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      // Re-fetch rather than patch state locally: the response the buyer now
      // needs to see is the filed claim, exactly as the server stored it.
      load();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (err) {
      const failure = err.response?.data;
      // Field errors go back under the fields they belong to; a bare `detail`
      // (window closed, already claimed) only belongs at the top.
      if (failure && typeof failure === 'object' && !failure.detail) setErrors(failure);
      setFormError(formatApiError(failure, 'Could not submit your claim. Please try again.'));
      // A 409 means a claim landed from somewhere else — show it rather than
      // leaving the buyer re-submitting a form that can never succeed.
      if (err.response?.status === 409) load();
    } finally {
      setSubmitting(false);
    }
  };

  /* ── Render ──────────────────────────────────────────────────────────── */

  const shell = (children) => (
    <div className="bg-gray-50 dark:bg-zinc-950 min-h-screen px-4 py-10">
      <Seo
        title="Return or exchange"
        description="Report damaged or wrong goods on a delivered Pronoun Jeans order."
        canonical={`/returns/${orderId}`}
        noindex
      />
      <div className="max-w-3xl mx-auto">
        <button onClick={() => navigate(-1)}
          className="inline-flex items-center gap-1.5 text-gray-500 dark:text-zinc-400 hover:text-accent text-sm font-semibold mb-5 transition-colors">
          <ArrowLeft className="w-4 h-4" /> Back
        </button>
        {children}
      </div>
    </div>
  );

  if (loading) {
    return shell(
      <div className="flex items-center justify-center py-24">
        <Loader className="animate-spin text-accent w-9 h-9" />
      </div>,
    );
  }

  if (loadError) {
    return shell(
      <Blocked icon={PackageX} tone="bg-gray-100 dark:bg-zinc-800 text-gray-400 dark:text-zinc-500"
        title="Order not available">
        {loadError}
        <ContactLine />
      </Blocked>,
    );
  }

  const closesAt = data.return_window_closes_at;

  // 1. Already claimed on.
  if (claim) {
    return shell(<ExistingClaim claim={claim} order={order} />);
  }

  // 2. Not delivered yet — the window has not started.
  if (order.status !== 'DELIVERED') {
    return shell(
      <Blocked icon={Clock} tone="bg-blue-50 dark:bg-blue-500/10 text-blue-500"
        title="This order has not been delivered yet">
        A return or exchange can be raised once the order is delivered, and then within{' '}
        {WINDOW_LABEL} of the delivery date. Order #{order.id} is currently{' '}
        <strong className="text-gray-700 dark:text-zinc-200">
          {order.status?.replace(/_/g, ' ').toLowerCase()}
        </strong>.
        <ContactLine />
      </Blocked>,
    );
  }

  // 3. Delivered, but the window has closed.
  if (!data.can_request_return) {
    return shell(
      <Blocked icon={ShieldAlert} tone="bg-red-50 dark:bg-red-500/10 text-red-500"
        title={`The ${WINDOW_LABEL} claim window has closed`}>
        Order #{order.id} was delivered on <strong className="text-gray-700 dark:text-zinc-200">
          {formatDate(order.delivered_at)}</strong>, so claims for damaged or wrong goods closed on{' '}
        <strong className="text-gray-700 dark:text-zinc-200">{formatDateTime(closesAt)}</strong>.
        <ContactLine />
      </Blocked>,
    );
  }

  // 4. Eligible — the form.
  const urgent = isClosingSoon(closesAt);
  const inputCls = 'w-full bg-white dark:bg-zinc-950 border border-gray-200 dark:border-white/10 text-gray-900 dark:text-zinc-100 text-sm rounded-xl px-3.5 py-2.5 placeholder:text-gray-400 dark:placeholder:text-zinc-600 focus:outline-none focus:border-accent transition-colors';

  return shell(
    <form onSubmit={submit} className="space-y-5">

      {/* Header */}
      <div>
        <h1 className="text-gray-900 dark:text-zinc-100 text-3xl font-black">Return or exchange</h1>
        <p className="text-gray-500 dark:text-zinc-400 text-sm mt-1.5">
          Order #{order.id} · delivered {formatDate(order.delivered_at)}
        </p>
      </div>

      {/* Window countdown */}
      <div className={`flex items-start gap-3 rounded-2xl border px-5 py-4 ${
        urgent
          ? 'bg-red-50 dark:bg-red-500/5 border-red-200 dark:border-red-500/20'
          : 'bg-amber-50 dark:bg-amber-400/5 border-amber-200 dark:border-amber-400/20'
      }`}>
        <Clock className={`w-5 h-5 shrink-0 mt-0.5 ${urgent ? 'text-red-500' : 'text-amber-500'}`} />
        <div>
          <p className={`text-sm font-bold ${urgent ? 'text-red-700 dark:text-red-400' : 'text-amber-800 dark:text-amber-300'}`}>
            {timeLeftLabel(closesAt)} — this window closes {formatDateTime(closesAt)}
          </p>
          <p className={`text-xs mt-1 leading-relaxed ${urgent ? 'text-red-600 dark:text-red-300' : 'text-amber-700 dark:text-amber-400'}`}>
            Claims for damaged or wrong goods must be reported within {WINDOW_LABEL} of the delivery
            date. After that we cannot accept one under our standard policy.
          </p>
        </div>
      </div>

      {/* What is covered */}
      <Card className="p-5">
        <div className="flex items-start gap-3">
          <Info className="w-5 h-5 text-gray-400 dark:text-zinc-500 shrink-0 mt-0.5" />
          <div className="text-xs text-gray-600 dark:text-zinc-400 leading-relaxed">
            <p className="font-bold text-gray-800 dark:text-zinc-200 mb-1">
              This form covers damaged goods and wrong goods only.
            </p>
            <p>
              Approved claims are resolved by an <strong>exchange for the same design, D.&nbsp;NO.,
              fabric, colour and size set</strong>, subject to stock — not a cash refund. Change of
              mind, a preference for another colour or design, a size set you chose yourself and
              unsold stock are not covered. Full terms are in our{' '}
              <Link to="/refund-policy" className="text-accent font-semibold hover:underline">
                Refund, Return, Exchange &amp; Cancellation Policy
              </Link>.
            </p>
          </div>
        </div>
      </Card>

      {/* 1 — items */}
      <Card className="p-5 sm:p-6">
        <SectionTitle step="1" title="Which items are affected?"
          hint="Tick the lines with a problem, and set how many pieces of each." />
        <div className="space-y-2.5">
          {order.items.map(item => {
            const picked = selected[item.id] !== undefined;
            return (
              <div key={item.id}
                className={`rounded-xl border px-4 py-3 transition-colors ${
                  picked
                    ? 'border-accent/50 bg-accent/5'
                    : 'border-gray-200 dark:border-white/10 hover:border-gray-300 dark:hover:border-white/20'
                }`}>
                <label className="flex items-start gap-3 cursor-pointer">
                  <input type="checkbox" checked={picked} onChange={() => toggleItem(item)}
                    className="mt-1 w-4 h-4 accent-red-700 cursor-pointer" />
                  <span className="flex-1 min-w-0">
                    <span className="block text-gray-900 dark:text-zinc-100 text-sm font-semibold">
                      {itemLabel(item)}
                    </span>
                    <span className="block text-gray-500 dark:text-zinc-400 text-xs mt-0.5">
                      {itemMeta(item)}
                    </span>
                    <span className="block text-gray-400 dark:text-zinc-500 text-xs mt-0.5">
                      {item.quantity} ordered · ₹{parseFloat(item.price).toFixed(2)}/pc
                    </span>
                  </span>
                </label>
                {picked && (
                  <div className="flex items-center gap-2.5 mt-3 ml-7">
                    <label className="text-gray-600 dark:text-zinc-400 text-xs font-semibold">
                      Pieces affected
                    </label>
                    <input type="number" min="1" max={item.quantity}
                      value={selected[item.id]}
                      onChange={e => setQty(item, e.target.value)}
                      className="w-20 bg-white dark:bg-zinc-950 border border-gray-200 dark:border-white/10 text-gray-900 dark:text-zinc-100 text-sm rounded-lg px-2.5 py-1.5 focus:outline-none focus:border-accent" />
                    <span className="text-gray-400 dark:text-zinc-500 text-xs">of {item.quantity}</span>
                  </div>
                )}
              </div>
            );
          })}
        </div>
        <FieldError>{errors.items}</FieldError>
      </Card>

      {/* 2 — reason */}
      <Card className="p-5 sm:p-6">
        <SectionTitle step="2" title="What is the problem?" />
        <div className="space-y-2.5">
          {(data.reasons ?? []).map(option => (
            <label key={option.value}
              className={`flex items-start gap-3 rounded-xl border px-4 py-3 cursor-pointer transition-colors ${
                reason === option.value
                  ? 'border-accent/50 bg-accent/5'
                  : 'border-gray-200 dark:border-white/10 hover:border-gray-300 dark:hover:border-white/20'
              }`}>
              <input type="radio" name="reason" value={option.value}
                checked={reason === option.value}
                onChange={() => { setReason(option.value); setErrors(e => ({ ...e, reason: '' })); }}
                className="mt-0.5 w-4 h-4 accent-red-700 cursor-pointer" />
              <span className="text-gray-800 dark:text-zinc-200 text-sm font-medium">{option.label}</span>
            </label>
          ))}
        </div>
        <FieldError>{errors.reason}</FieldError>
      </Card>

      {/* 3 — details */}
      <Card className="p-5 sm:p-6">
        <SectionTitle step="3" title="Tell us what you found"
          hint="What is damaged, or what arrived instead of what you ordered. The more specific, the faster we can verify it." />
        <textarea rows={4} value={details}
          onChange={e => { setDetails(e.target.value); setErrors(er => ({ ...er, details: '' })); }}
          placeholder="e.g. 4 pieces in the 32 size have torn back pockets, and 2 pieces are a lighter wash than the D. NO. ordered."
          className={inputCls} />
        <div className="flex items-center justify-between mt-1.5">
          <FieldError>{errors.details}</FieldError>
          <span className="text-gray-400 dark:text-zinc-500 text-xs ml-auto">
            {details.trim().length}/20 minimum
          </span>
        </div>
      </Card>

      {/* 4 — video */}
      <Card className="p-5 sm:p-6">
        <SectionTitle step="4" title="Parcel-opening video (compulsory)"
          hint="Every damage or wrong-goods claim needs one. Photos alone may not be enough to verify a claim." />

        <ul className="space-y-1.5 mb-5">
          {VIDEO_RULES.map(rule => (
            <li key={rule} className="flex items-start gap-2 text-xs text-gray-600 dark:text-zinc-400">
              <CheckCircle2 className="w-3.5 h-3.5 text-green-500 shrink-0 mt-0.5" /> {rule}
            </li>
          ))}
        </ul>

        {videoFile ? (
          <div className="flex items-center gap-3 rounded-xl border border-green-200 dark:border-green-500/20 bg-green-50 dark:bg-green-500/5 px-4 py-3">
            <FileVideo className="w-5 h-5 text-green-600 dark:text-green-400 shrink-0" />
            <div className="flex-1 min-w-0">
              <p className="text-green-800 dark:text-green-300 text-sm font-semibold truncate">{videoFile.name}</p>
              <p className="text-green-700 dark:text-green-400 text-xs">{(videoFile.size / MB).toFixed(1)} MB</p>
            </div>
            <button type="button" onClick={() => setVideoFile(null)}
              className="text-green-700 dark:text-green-400 hover:text-red-600 p-1 transition-colors"
              aria-label="Remove video">
              <X className="w-4 h-4" />
            </button>
          </div>
        ) : (
          <label className="flex flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-gray-200 dark:border-white/10 hover:border-accent/40 px-4 py-8 cursor-pointer transition-colors">
            <Upload className="w-6 h-6 text-gray-400 dark:text-zinc-500" />
            <span className="text-gray-700 dark:text-zinc-300 text-sm font-semibold">Upload the video</span>
            <span className="text-gray-400 dark:text-zinc-500 text-xs">
              MP4, MOV, WEBM or 3GP · up to {maxVideoMb} MB
            </span>
            <input type="file" accept="video/*" className="hidden"
              onChange={e => pickVideo(e.target.files?.[0])} />
          </label>
        )}

        <div className="flex items-center gap-3 my-4">
          <span className="h-px flex-1 bg-gray-200 dark:bg-white/10" />
          <span className="text-gray-400 dark:text-zinc-500 text-xs font-semibold uppercase tracking-widest">or</span>
          <span className="h-px flex-1 bg-gray-200 dark:bg-white/10" />
        </div>

        <label className="block text-gray-700 dark:text-zinc-300 text-xs font-bold mb-2">
          Paste a link to the video
        </label>
        <input type="url" value={videoUrl}
          onChange={e => { setVideoUrl(e.target.value); setErrors(er => ({ ...er, unboxing_video: '' })); }}
          placeholder="https://drive.google.com/… · WhatsApp, Drive, WeTransfer or YouTube"
          className={inputCls} />
        <p className="text-gray-400 dark:text-zinc-500 text-xs mt-1.5">
          Use this if your clip is larger than {maxVideoMb} MB. Please make sure the link is
          viewable by anyone who has it.
        </p>
        <FieldError>{errors.unboxing_video}</FieldError>
      </Card>

      {/* 5 — photos */}
      <Card className="p-5 sm:p-6">
        <SectionTitle step="5" title="Photographs (optional)"
          hint={`Close-ups of the damage or the wrong goods. Up to ${maxPhotos}.`} />
        {photos.length > 0 && (
          <div className="grid grid-cols-3 sm:grid-cols-4 gap-3 mb-4">
            {photos.map((_, i) => (
              <div key={i} className="relative group">
                <img src={photoPreviews[i]} alt={`Claim photo ${i + 1}`}
                  className="w-full aspect-square object-cover rounded-xl border border-gray-200 dark:border-white/10" />
                <button type="button"
                  onClick={() => setPhotos(prev => prev.filter((_, idx) => idx !== i))}
                  className="absolute -top-2 -right-2 bg-white dark:bg-zinc-800 border border-gray-200 dark:border-white/10 text-gray-500 hover:text-red-600 rounded-full p-1 shadow-sm transition-colors"
                  aria-label={`Remove photo ${i + 1}`}>
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}
        {photos.length < maxPhotos && (
          <label className="inline-flex items-center gap-2 text-sm font-semibold text-gray-700 dark:text-zinc-300 border border-gray-200 dark:border-white/10 hover:border-accent/40 rounded-xl px-4 py-2.5 cursor-pointer transition-colors">
            <Camera className="w-4 h-4" /> Add photos
            <input type="file" accept="image/*" multiple className="hidden"
              onChange={e => pickPhotos(e.target.files)} />
          </label>
        )}
      </Card>

      {/* 6 — contact */}
      <Card className="p-5 sm:p-6">
        <SectionTitle step="6" title="Where can we reach you?"
          hint="Our team may call about the video or the goods before approving the exchange." />
        <input type="tel" value={phone} inputMode="numeric"
          onChange={e => { setPhone(e.target.value); setErrors(er => ({ ...er, contact_phone: '' })); }}
          placeholder="10-digit mobile number"
          className={inputCls} />
        <FieldError>{errors.contact_phone}</FieldError>
      </Card>

      {/* 7 — declarations */}
      <Card className="p-5 sm:p-6">
        <SectionTitle step="7" title="Before you submit" />
        <div className="space-y-3">
          <label className="flex items-start gap-3 cursor-pointer">
            <input type="checkbox" checked={unused}
              onChange={e => { setUnused(e.target.checked); setErrors(er => ({ ...er, goods_unused_confirmed: '' })); }}
              className="mt-0.5 w-4 h-4 accent-red-700 cursor-pointer shrink-0" />
            <span className="text-gray-700 dark:text-zinc-300 text-sm leading-relaxed">
              The goods are <strong>unused, unwashed and unaltered</strong>, apart from the damage
              itself, and still carry their original tags.
            </span>
          </label>
          <FieldError>{errors.goods_unused_confirmed}</FieldError>

          <label className="flex items-start gap-3 cursor-pointer">
            <input type="checkbox" checked={packaging}
              onChange={e => { setPackaging(e.target.checked); setErrors(er => ({ ...er, packaging_kept_confirmed: '' })); }}
              className="mt-0.5 w-4 h-4 accent-red-700 cursor-pointer shrink-0" />
            <span className="text-gray-700 dark:text-zinc-300 text-sm leading-relaxed">
              I will keep the <strong>original packaging, labels and invoice</strong> until this
              claim is resolved, and I will not dispatch anything back until your team sends me
              return instructions.
            </span>
          </label>
          <FieldError>{errors.packaging_kept_confirmed}</FieldError>
        </div>
      </Card>

      {formError && (
        <div className="flex items-start gap-2.5 rounded-xl border border-red-200 dark:border-red-500/20 bg-red-50 dark:bg-red-500/5 px-4 py-3">
          <AlertCircle className="w-5 h-5 text-red-500 shrink-0 mt-0.5" />
          <p className="text-red-700 dark:text-red-400 text-sm font-semibold">{formError}</p>
        </div>
      )}

      <div className="flex items-center gap-3 flex-wrap pb-4">
        <button type="submit" disabled={submitting}
          className="inline-flex items-center gap-2 bg-accent hover:bg-red-800 disabled:opacity-60 disabled:cursor-not-allowed text-white text-sm font-bold px-6 py-3 rounded-xl transition-colors">
          {submitting
            ? <><Loader className="animate-spin w-4 h-4" /> Submitting your claim…</>
            : <>Submit claim</>}
        </button>
        <Link to="/dashboard"
          className="text-gray-500 dark:text-zinc-400 hover:text-accent text-sm font-semibold transition-colors">
          Cancel
        </Link>
        {submitting && videoFile && (
          <span className="text-gray-400 dark:text-zinc-500 text-xs">
            Uploading {(videoFile.size / MB).toFixed(0)} MB — this can take a minute.
          </span>
        )}
      </div>
    </form>,
  );
};

export default ReturnRequest;
