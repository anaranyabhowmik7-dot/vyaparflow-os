import { useEffect } from "react";
import { useRouter } from "next/router";
import { getToken } from "../lib/api";

export default function HomePage() {
  const router = useRouter();
  useEffect(() => {
    router.replace(getToken() ? "/dashboard" : "/login");
  }, [router]);
  return <div className="container"><p>Loading VyaparFlow OS...</p></div>;
}
