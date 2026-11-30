import { create } from 'zustand';

// What the floating WhatsApp button should ask about.
//
// The button lives in App.jsx, outside the router's page elements, so it has
// no idea which product the visitor is looking at. A page that knows its
// subject publishes it here on mount and withdraws it on unmount; the button
// reads it and falls back to the generic enquiry everywhere else.
//
// Deliberately a withdrawal, not a stale value: a buyer who leaves a product
// page and taps WhatsApp from the catalogue must not open a chat naming a
// design they have navigated away from. `clearSubject` takes the subject it
// is retiring and is a no-op if something else has already published a newer
// one, because React runs the next page's effect before the previous page's
// cleanup in some transitions — clearing blind would wipe the live subject.

export const useEnquiryStore = create((set, get) => ({
  /** { message: string, label: string } — or null for the generic enquiry. */
  subject: null,

  setSubject: (subject) => set({ subject }),

  clearSubject: (subject) => {
    if (!subject || get().subject === subject) set({ subject: null });
  },
}));
