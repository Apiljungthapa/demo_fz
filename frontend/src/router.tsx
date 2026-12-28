import { lazy, Suspense, type ReactNode } from "react";
import { createBrowserRouter, Outlet, ScrollRestoration, useRouteError } from "react-router";
import { Loading } from "./components/ui";
import PublicLayout from "./layouts/PublicLayout";
import BookingConfirmedPage from "./pages/public/BookingConfirmedPage";
import { ADMIN, STAFF_LOGIN } from "./config/admin";
import { RequirePerm } from "./lib/auth";
import BookingPage from "./pages/public/BookingPage";
import ContactPage from "./pages/public/ContactPage";
import GalleryPage from "./pages/public/GalleryPage";
import HomePage from "./pages/public/HomePage";
import NotFoundPage from "./pages/public/NotFoundPage";
import PhotoCreditsPage from "./pages/public/PhotoCreditsPage";
import RestaurantPage from "./pages/public/RestaurantPage";
import RoomDetailPage from "./pages/public/RoomDetailPage";
import RoomsPage from "./pages/public/RoomsPage";

// The admin area (and its chart library) loads only when someone opens it.
const AdminLayout = lazy(() => import("./layouts/AdminLayout"));
const LoginPage = lazy(() => import("./pages/admin/LoginPage"));
const DashboardPage = lazy(() => import("./pages/admin/DashboardPage"));
const BookingsPage = lazy(() => import("./pages/admin/BookingsPage"));
const BookingDetailPage = lazy(() => import("./pages/admin/BookingDetailPage"));
const AdminRoomsPage = lazy(() => import("./pages/admin/RoomsPage"));
const RoomEditPage = lazy(() => import("./pages/admin/RoomEditPage"));
const ActivityPage = lazy(() => import("./pages/admin/ActivityPage"));
const StaffPage = lazy(() => import("./pages/admin/StaffPage"));
const BiometricPage = lazy(() => import("./pages/admin/BiometricPage"));
const MenuPage = lazy(() => import("./pages/admin/MenuPage"));
const PricesPage = lazy(() => import("./pages/admin/PricesPage"));
const GalleryAdminPage = lazy(() => import("./pages/admin/GalleryAdminPage"));
const AccountPage = lazy(() => import("./pages/admin/AccountPage"));
// Restaurant, front desk, stock and payroll screens
const OpsLayout = lazy(() => import("./ops/OpsLayout"));
const OpsDashboard = lazy(() => import("./ops/pages/Dashboard"));
const OpsRooms = lazy(() => import("./ops/pages/Rooms"));
const OpsPos = lazy(() => import("./ops/pages/Pos"));
const OpsBillCancels = lazy(() => import("./ops/pages/BillCancels"));
const OpsKitchen = lazy(() => import("./ops/pages/Kitchen"));
const OpsStock = lazy(() => import("./ops/pages/Inventory"));
const OpsReports = lazy(() => import("./ops/pages/Reports"));
const OpsPayroll = lazy(() => import("./ops/pages/Salary"));
const OpsSettings = lazy(() => import("./ops/pages/Settings"));

function Lazy({ children }: { children: ReactNode }) {
  return <Suspense fallback={<Loading />}>{children}</Suspense>;
}

function Root() {
  return (
    <>
      <ScrollRestoration getKey={(location) => location.pathname} />
      <Outlet />
    </>
  );
}

function RouteError() {
  const error = useRouteError() as Error | undefined;
  const isChunk = error?.message?.includes("dynamically imported module");
  return (
    <div className="container section" style={{ maxWidth: 720 }}>
      <h1 className="h1">Something went wrong</h1>
      <p className="lead muted" style={{ margin: "16px 0 32px" }}>
        {isChunk ? "The website was updated while you had it open. Reload the page to continue." : "Please reload the page and try again."}
      </p>
      <button type="button" className="btn btn-dark" onClick={() => window.location.reload()}>
        Reload the page
      </button>
    </div>
  );
}

export const router = createBrowserRouter([
  {
    element: <Root />,
    errorElement: <RouteError />,
    children: [
      {
        element: <PublicLayout />,
        children: [
          { index: true, element: <HomePage /> },
          { path: "rooms", element: <RoomsPage /> },
          { path: "rooms/:slug", element: <RoomDetailPage /> },
          { path: "book", element: <BookingPage /> },
          { path: "booking", element: <BookingConfirmedPage /> },
          { path: "booking/:reference", element: <BookingConfirmedPage /> },
          { path: "restaurant", element: <RestaurantPage /> },
          { path: "gallery", element: <GalleryPage /> },
          { path: "contact", element: <ContactPage /> },
          { path: "photo-credits", element: <PhotoCreditsPage /> },
          { path: "*", element: <NotFoundPage /> },
        ],
      },
      {
        path: ADMIN.slice(1) + "/login",
        element: (
          <Lazy>
            <LoginPage />
          </Lazy>
        ),
      },
      {
        path: STAFF_LOGIN.slice(1),
        element: (
          <Lazy>
            <LoginPage portal="staff" />
          </Lazy>
        ),
      },
      {
        path: ADMIN.slice(1),
        element: (
          <Lazy>
            <AdminLayout />
          </Lazy>
        ),
        children: [
          { index: true, element: <Lazy><RequirePerm perm="dashboard"><DashboardPage /></RequirePerm></Lazy> },
          { path: "bookings", element: <Lazy><RequirePerm perm="bookings"><BookingsPage /></RequirePerm></Lazy> },
          { path: "bookings/:id", element: <Lazy><RequirePerm perm="bookings"><BookingDetailPage /></RequirePerm></Lazy> },
          { path: "rooms", element: <Lazy><RequirePerm perm="rooms"><AdminRoomsPage /></RequirePerm></Lazy> },
          { path: "rooms/new", element: <Lazy><RequirePerm perm="rooms"><RoomEditPage /></RequirePerm></Lazy> },
          { path: "rooms/:id", element: <Lazy><RequirePerm perm="rooms"><RoomEditPage /></RequirePerm></Lazy> },
          { path: "prices", element: <Lazy><RequirePerm perm="prices"><PricesPage /></RequirePerm></Lazy> },
          { path: "gallery", element: <Lazy><RequirePerm perm="gallery"><GalleryAdminPage /></RequirePerm></Lazy> },
          { path: "menu", element: <Lazy><RequirePerm perm="menu"><MenuPage /></RequirePerm></Lazy> },
          { path: "team", element: <Lazy><RequirePerm perm="staff"><StaffPage /></RequirePerm></Lazy> },
          { path: "biometric", element: <Lazy><RequirePerm perm="biometric"><BiometricPage /></RequirePerm></Lazy> },
          { path: "activity", element: <Lazy><RequirePerm perm="activity"><ActivityPage /></RequirePerm></Lazy> },
          { path: "account", element: <Lazy><RequirePerm perm="account"><AccountPage /></RequirePerm></Lazy> },
          {
            element: <Lazy><OpsLayout /></Lazy>,
            children: [
              { path: "business", element: <Lazy><RequirePerm perm="dashboard"><OpsDashboard /></RequirePerm></Lazy> },
              { path: "reports", element: <Lazy><RequirePerm perm="reports"><OpsReports /></RequirePerm></Lazy> },
              { path: "front-desk", element: <Lazy><RequirePerm perm="frontdesk"><OpsRooms /></RequirePerm></Lazy> },
              { path: "restaurant", element: <Lazy><RequirePerm perm="pos"><OpsPos /></RequirePerm></Lazy> },
              { path: "bill-cancellations", element: <Lazy><RequirePerm perm="pos|frontdesk|reports|cancelbills"><OpsBillCancels /></RequirePerm></Lazy> },
              { path: "kitchen", element: <Lazy><RequirePerm perm="kitchen"><OpsKitchen /></RequirePerm></Lazy> },
              { path: "stock", element: <Lazy><RequirePerm perm="stock"><OpsStock /></RequirePerm></Lazy> },
              { path: "payroll", element: <Lazy><RequirePerm perm="payroll"><OpsPayroll /></RequirePerm></Lazy> },
              { path: "settings", element: <Lazy><RequirePerm perm="settings"><OpsSettings /></RequirePerm></Lazy> },
            ],
          },
          { path: "*", element: <NotFoundPage /> },
        ],
      },
    ],
  },
]);
