import { useState, useEffect, useRef } from 'react';
import { IconPhone } from '@tabler/icons-react';
import logo from '@/assets/images/royal_crest_logo.svg';
import { LAYER } from '@/lib/layers';
import { BUSINESS, callLabel, telHref } from '@/lib/business';
import { section } from '@/lib/links';

const links = [
  { label: 'Services',  id: 'services'     },
  { label: 'Portfolio', id: 'portfolio'    },
  { label: 'About',     id: 'about'        },
  { label: 'Reviews',   id: 'testimonials' },
  { label: 'Contact',   id: 'contact'      },
];

/**
 * overPicture: the id of a full-screen picture (the house tour). While it is behind the header,
 * the bar stays transparent with light text over a soft dark fade, so the picture runs to the top
 * of the screen; past it the header turns solid as on every other page.
 */
export default function Header({
  quoteHref = section('contact'),
  overPicture,
}: { quoteHref?: string; overPicture?: string }) {
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);
  const [onPicture, setOnPicture] = useState(Boolean(overPicture));
  const scrollMarkerRef = useRef<HTMLDivElement>(null);
  const light = onPicture && !open;

  // Observes a 40px marker instead of listening to scroll, so nothing runs per scroll frame.
  useEffect(() => {
    const marker = scrollMarkerRef.current;
    if (!marker) return;
    const observer = new IntersectionObserver(([entry]) =>
      setScrolled(!entry.isIntersecting),
    );
    observer.observe(marker);
    return () => observer.disconnect();
  }, []);

  // True while the picture covers the strip at the top of the screen where the header sits.
  useEffect(() => {
    const picture = overPicture ? document.getElementById(overPicture) : null;
    if (!picture) return;
    const observer = new IntersectionObserver(
      ([entry]) => setOnPicture(entry.isIntersecting),
      // From 1px down, so the picture's bottom edge resting on the top of the screen doesn't count.
      { rootMargin: '-1px 0px -92% 0px' },
    );
    observer.observe(picture);
    return () => observer.disconnect();
  }, [overPicture]);

  useEffect(() => {
    document.body.style.overflow = open ? 'hidden' : '';
    return () => { document.body.style.overflow = ''; };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);

  const close = () => setOpen(false);

  return (
    <>
      <div
        ref={scrollMarkerRef}
        aria-hidden="true"
        className="pointer-events-none absolute top-0 left-0 h-10 w-px"
      />
      <header
        // Solid while the menu is open: on short phones its links scroll behind the header.
        className={`fixed top-0 left-0 right-0 ${LAYER.header} border-b transition-all duration-300 ${
          scrolled ? 'py-3' : 'py-5'
        } ${scrolled && !light ? 'shadow-[0_1px_24px_rgba(0,0,0,0.07)]' : ''} ${
          light
            ? 'bg-transparent border-transparent'
            : scrolled || open
              ? 'bg-bg border-surface'
              : 'bg-transparent border-transparent'
        }`}
      >
        {/* A dark fade behind the light text, running past the bar so it has no visible edge */}
        <div
          aria-hidden="true"
          className={`pointer-events-none absolute inset-x-0 top-0 h-[170%] bg-linear-to-b from-deep/60 via-deep/25 to-transparent transition-opacity duration-300 ${
            light ? 'opacity-100' : 'opacity-0'
          }`}
        />
        <div className="relative max-w-[1260px] mx-auto px-6 lg:px-10 flex items-center">
          <a href={section('hero')} onClick={close} className="flex items-center flex-shrink-0">
            <img src={logo.src} alt={BUSINESS.name} width={logo.width} height={logo.height} className={`h-16 w-auto transition-[filter] duration-300 ${light ? 'brightness-0 invert-[0.97]' : ''}`} />
          </a>

          <nav aria-label="Main" className="hidden md:flex items-center gap-5 lg:gap-8 ml-auto">
            {links.map(({ label, id }) => (
              <a
                key={id}
                href={section(id)}
                // No room for every link below lg; "Get a Quote" already leads to Contact.
                className={`text-[0.82rem] font-medium transition-colors ${
                  light ? 'text-bg hover:text-surface' : 'text-text/70 hover:text-text'
                } ${
                  id === 'contact' ? 'hidden lg:inline' : ''
                }`}
              >
                {label}
              </a>
            ))}
          </nav>

          <a
            href={telHref}
            aria-label={callLabel}
            className={`hidden md:inline-flex ml-5 lg:ml-8 items-center gap-1.5 whitespace-nowrap text-[0.82rem] font-semibold tabular-nums transition-colors ${
              light ? 'text-bg hover:text-surface' : 'text-text hover:text-accent-ink'
            }`}
          >
            <IconPhone aria-hidden="true" className={`h-4 w-4 flex-shrink-0 ${light ? 'text-bg/85' : 'text-accent'}`} />
            {BUSINESS.phone.display}
          </a>

          <a
            href={quoteHref}
            className={`rounded-2xl hidden md:inline-flex ml-4 lg:ml-6 items-center whitespace-nowrap px-5 py-2.5 text-[0.76rem] font-semibold tracking-[0.07em] uppercase transition-colors duration-200 ${
              light ? 'bg-bg text-deep hover:bg-surface' : 'bg-deep text-bg hover:bg-accent-ink'
            }`}
          >
            Get a Quote
          </a>

          <button
            onClick={() => setOpen(!open)}
            aria-label={open ? 'Close menu' : 'Open menu'}
            aria-expanded={open}
            aria-controls="mobile-menu"
            className="md:hidden ml-auto flex flex-col gap-[5px] p-2"
          >
            <span className={`block w-5 h-[1.5px] ${light ? 'bg-bg' : 'bg-text'} transition-all origin-center ${open ? 'translate-y-[6.5px] rotate-45' : ''}`} />
            <span className={`block w-5 h-[1.5px] ${light ? 'bg-bg' : 'bg-text'} transition-all ${open ? 'opacity-0 scale-x-0' : ''}`} />
            <span className={`block w-5 h-[1.5px] ${light ? 'bg-bg' : 'bg-text'} transition-all origin-center ${open ? '-translate-y-[6.5px] -rotate-45' : ''}`} />
          </button>
        </div>
      </header>

      <nav
        id="mobile-menu"
        aria-label="Mobile"
        inert={!open}
        className={`md:hidden fixed inset-0 ${LAYER.mobileMenu} bg-bg flex flex-col overflow-y-auto px-8 pt-28 pb-10 transition-all duration-300 ${
          open ? 'opacity-100 pointer-events-auto' : 'opacity-0 pointer-events-none'
        }`}
      >
        {links.map(({ label, id }) => (
          <a
            key={id}
            href={section(id)}
            onClick={close}
            className="font-heading text-[1.6rem] font-normal leading-tight text-left py-3.5 text-text"
          >
            {label}
          </a>
        ))}
        <a
          href={quoteHref}
          onClick={close}
          className="rounded-2xl mt-10 w-full py-4 text-center text-[0.85rem] font-semibold tracking-widest uppercase bg-deep text-bg hover:bg-accent-ink transition-colors duration-200"
        >
          Get a Quote
        </a>
        <a
          href={telHref}
          onClick={close}
          aria-label={callLabel}
          className="rounded-2xl mt-3 w-full py-4 flex flex-shrink-0 items-center justify-center gap-2 border border-text/20 text-[0.95rem] font-semibold tabular-nums text-text hover:border-text transition-colors duration-200"
        >
          <IconPhone aria-hidden="true" className="h-[1.125rem] w-[1.125rem] flex-shrink-0 text-accent" />
          {BUSINESS.phone.display}
        </a>
      </nav>
    </>
  );
}
