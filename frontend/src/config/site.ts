/**
 * Hotel details shown across the website. These are made-up details for the demo:
 * for a real hotel, change the name, address, phone and email here.
 */
export const site = {
  name: "ForthPOS Demo Hotel",
  shortName: "ForthPOS Demo Hotel",
  tagline: "A comfortable place to stay",
  intro: "This is a sample hotel that shows what ForthPOS can do: online room booking, front desk, restaurant billing, kitchen, stock, payroll and reports in one place.",

  // Money
  currencyLabel: "Rs",
  locale: "en-IN",

  // Contact
  address: ["Demo Street 1 (sample address)", "Kathmandu, Nepal"],
  phone: "01-0000000",
  email: "hello@forthpos.example",
  receptionHours: "Open 24 hours",
  // Optional link to the hotel on a map, e.g. a Google Maps share link. Leave empty to hide.
  mapUrl: "",

  // "Before you arrive" on the home and contact pages
  arrival: [
    { label: "Check in", value: "From 12:00 PM" },
    { label: "Check out", value: "Until 12:00 PM" },
    { label: "Breakfast", value: "8:00 AM, in the restaurant" },
    { label: "Wi-Fi", value: "Free in all rooms" },
    { label: "Parking", value: "Underground parking available" },
  ],

  // Restaurant opening hours
  restaurantHours: [
    { label: "Breakfast", value: "8:00 AM" },
    { label: "Lunch", value: "10:00 AM" },
    { label: "Dinner", value: "6:00 PM" },
  ],

  maxGuestsInSearch: 6,
} as const;

export const nav = [
  { to: "/", label: "Home" },
  { to: "/rooms", label: "Rooms" },
  { to: "/restaurant", label: "Restaurant" },
  { to: "/gallery", label: "Gallery" },
  { to: "/contact", label: "Contact" },
] as const;
