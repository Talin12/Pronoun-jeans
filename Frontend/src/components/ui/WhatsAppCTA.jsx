import React from 'react';
import { BUSINESS, waHref, WHATSAPP_ENQUIRY } from '../../content/seoContent';
import { useEnquiryStore } from '../../store/useEnquiryStore';
import WhatsAppIcon from './WhatsAppIcon';

// Floating on every page. On a product page it carries that product into the
// chat: the page publishes a subject to useEnquiryStore, so a buyer who taps
// this from a design they are reading opens WhatsApp with the design number,
// colour, MOQ and link already written. Everywhere else it falls back to the
// generic enquiry, which is all the button ever used to send.
const WhatsAppCTA = () => {
  const subject = useEnquiryStore((s) => s.subject);
  const message = subject?.message || WHATSAPP_ENQUIRY;
  // Named rather than "Chat on WhatsApp" when there is a subject: a screen
  // reader user deserves to know the message will name the product, and the
  // tooltip tells a sighted one the same thing before they commit to a tap.
  const label = subject?.label
    ? `Enquire on WhatsApp about ${subject.label}`
    : 'Chat on WhatsApp';

  return (
    <a
      href={waHref(BUSINESS.whatsapp, message)}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={label}
      title={label}
      className="fixed bottom-6 right-6 z-[60] flex items-center justify-center w-14 h-14 rounded-full shadow-lg hover:shadow-xl hover:-translate-y-1 transition-all duration-200 text-white"
      style={{ backgroundColor: '#25D366' }}
    >
      <WhatsAppIcon className="w-7 h-7" />
    </a>
  );
};

export default WhatsAppCTA;
