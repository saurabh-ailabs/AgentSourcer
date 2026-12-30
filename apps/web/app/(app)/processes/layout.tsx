import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("nav"))("processes") };
}

export default function Layout({ children }: LayoutProps<"/processes">) {
  return children;
}
