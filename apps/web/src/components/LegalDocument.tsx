import { Footer } from "@/components/Footer";
import { LEGAL_OPERATOR, LEGAL_UPDATED, type LegalSection } from "@/lib/legal";

const SUPPORT_EMAIL = process.env.NEXT_PUBLIC_SUPPORT_EMAIL ?? "";

/** Public copy of the text the mobile app shows; both stores link to these pages. */
export function LegalDocument({ title, intro, sections }: { title: string; intro: string; sections: LegalSection[] }) {
  return (
    <>
      <article className="mx-auto max-w-3xl px-5 py-10 md:py-14 text-[#0F172A]">
        <h1 className="text-3xl font-extrabold tracking-tight">{title}</h1>
        <p className="mt-2 text-sm text-slate-500">Cập nhật lần cuối: {LEGAL_UPDATED}</p>
        <p className="mt-6 text-base leading-7">{intro}</p>
        {sections.map((section) => (
          <section key={section.title} className="mt-8">
            <h2 className="text-lg font-bold">{section.title}</h2>
            {section.paragraphs.map((paragraph) => (
              <p key={paragraph} className="mt-3 text-base leading-7 text-slate-700">
                {paragraph}
              </p>
            ))}
          </section>
        ))}
        {LEGAL_OPERATOR ? <p className="mt-8 text-base leading-7">Đơn vị vận hành: {LEGAL_OPERATOR}</p> : null}
        {SUPPORT_EMAIL ? (
          <p className="mt-3 text-base leading-7">
            Liên hệ:{" "}
            <a className="font-semibold text-[#006591] underline" href={`mailto:${SUPPORT_EMAIL}`}>
              {SUPPORT_EMAIL}
            </a>
          </p>
        ) : null}
      </article>
      <Footer />
    </>
  );
}
