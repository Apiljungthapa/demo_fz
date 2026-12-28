import { photoCredits } from "../../config/photoCredits";
import { useTitle } from "../../lib/hooks";

export default function PhotoCreditsPage() {
  useTitle("Photo credits");
  return (
    <>
      <section className="dark">
        <div className="container page-hero">
          <h1 className="h1">Photo credits</h1>
          <p className="lead">Some photos on this website are used under free licences. Thank you to the photographers.</p>
        </div>
      </section>
      <section className="container section">
        <ul className="credits">
          {photoCredits.map((c) => (
            <li key={c.source}>
              <div>
                <p className="strong">{c.usedFor}</p>
                <p>
                  <a href={c.source} target="_blank" rel="noreferrer">
                    {c.title}
                  </a>{" "}
                  by {c.author || "unknown author"}
                </p>
                <p className="muted">
                  {c.licenseUrl ? (
                    <a href={c.licenseUrl} target="_blank" rel="noreferrer">
                      {c.license}
                    </a>
                  ) : (
                    c.license
                  )}
                  , via Wikimedia Commons. Resized.
                </p>
              </div>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
