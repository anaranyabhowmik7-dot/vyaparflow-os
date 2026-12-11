import { useEffect, useState } from "react";
import { useRouter } from "next/router";
import "../styles/globals.css";
import Navbar from "../components/Navbar";
import { getToken } from "../lib/api";

const PUBLIC_ROUTES = ["/", "/login", "/signup"];

export default function App({ Component, pageProps }) {
  const router = useRouter();
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
    const isPublic = PUBLIC_ROUTES.includes(router.pathname);
    const token = getToken();
    if (!isPublic && !token) {
      router.replace("/login");
    } else {
      setReady(true);
    }
  }, [router.pathname]);

  const showNav = !PUBLIC_ROUTES.includes(router.pathname);

  if (!ready && showNav) {
    return <div className="container"><p>Checking authentication...</p></div>;
  }

  return (
    <>
      {showNav && <Navbar />}
      <Component {...pageProps} />
    </>
  );
}
