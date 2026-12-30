import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("nav"))("jobs") };
}

export default function Layout({ children }: LayoutProps<"/jobs">) {
  return children;
}
