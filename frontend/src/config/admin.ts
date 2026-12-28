/**
 * Where the admin panel and the staff login live on the website.
 * Change the words to anything you like (letters, numbers and dashes), or set them when building:
 *   VITE_ADMIN_SLUG=myhotel  VITE_STAFF_SLUG=desk
 * Keep them private: only the people who need them should know these addresses.
 */
const clean = (value: string | undefined, fallback: string) => (value ?? "").trim().replace(/[^a-zA-Z0-9-]/g, "") || fallback;

/** Admin login and panel, for example /admin */
export const ADMIN = "/" + clean(import.meta.env.VITE_ADMIN_SLUG, "admin");
/** Staff login, for example /staff. Staff then work inside the panel, with only the bookings section. */
export const STAFF_LOGIN = "/" + clean(import.meta.env.VITE_STAFF_SLUG, "staff");
