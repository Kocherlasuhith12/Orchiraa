import { Suspense } from "react";
import { SignInPage } from "@/components/sign-in";

export const metadata = { title: "Sign in · Orchiraa" };

export default function Page() {
  return <Suspense><SignInPage /></Suspense>;
}
