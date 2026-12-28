/**
 * The ForthPOS logo: a white "F" drawn like the lines of a bill, on the brand gradient.
 * Pass a size in pixels, or leave it out and size the .logo in CSS (the site header does,
 * so it can shrink on phones).
 */
export function Logo({ size }: { size?: number }) {
  const style = size ? { width: size, height: size, padding: Math.round(size * 0.1) } : undefined;
  return (
    <span className="logo" style={style} aria-hidden="true">
      <svg viewBox="0 0 64 64" width={size ?? 64} height={size ?? 64} fill="#fff">
        <rect x="14" y="10" width="10" height="44" rx="3" />
        <rect x="14" y="10" width="36" height="10" rx="3" />
        <rect x="14" y="28" width="26" height="9" rx="3" />
        <circle cx="46" cy="48" r="6" fill="#93c5fd" />
      </svg>
    </span>
  );
}
