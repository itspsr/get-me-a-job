import "./style.css";

const title = "Get Me a Job | Open-Source AI Resume Matcher and Job Tracker";
const description = "Match a PDF or DOCX resume to jobs, verify employer links, draft tailored applications, and track follow-ups with Get Me a Job.";
const image = "https://raw.githubusercontent.com/itspsr/get-me-a-job/main/docs/social-preview.png";

export const metadata = {
  title,
  description,
  applicationName: "Get Me a Job",
  keywords: ["AI resume matcher", "open-source job search", "application tracker", "resume parser", "job link validator", "cover letter drafts"],
  icons: { icon: "/mark.svg" },
  openGraph: { type: "website", title, description, images: [{ url: image, width: 1200, height: 630, alt: "Get Me a Job dashboard with sample jobs" }] },
  twitter: { card: "summary_large_image", title, description, images: [image] },
};

export default function RootLayout({ children }) {
  return <html lang="en"><body>{children}</body></html>;
}
