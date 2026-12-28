import { Outlet } from "react-router";
import { Footer, Header } from "../components/SiteChrome";

export default function PublicLayout() {
  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <Header />
      <main id="main">
        <Outlet />
      </main>
      <Footer />
    </>
  );
}
