import React from 'react';
import { Link } from 'react-router-dom';
import './AboutPage.css';

const features = [
  { icon: 'D', title: 'See the receipts', body: 'Live dashboards from HUD, BLS, CMS, Congress.gov, FEC, and other public sources. Every chart keeps its source attached.' },
  { icon: 'S', title: 'Propose solutions', body: 'Structured civic proposals connect the problem, evidence, cost, precedent, and public response.' },
  { icon: 'M', title: 'Make it travel', body: 'Video, images, and text stay connected to the issue, proposal, bill, or public official they discuss.' },
  { icon: 'A', title: 'Deliver it', body: 'Turn attention into action by finding and contacting the representatives who can actually respond.' },
  { icon: 'K', title: 'Keep score', body: 'Follow sourced promises, commitments, votes, and outcomes instead of relying on campaign-season memory.' },
  { icon: 'Q', title: 'Ask the data', body: 'A grounded civic guide answers from the platform\'s evidence and links people back to the underlying record.' },
  { icon: 'F', title: 'Forecast together', body: 'Make non-monetary civic forecasts and compare expectations with what eventually happens.' },
  { icon: 'R', title: 'Run for office', body: 'Practical guidance for filing deadlines, eligibility, ballot access, and the administrative path to becoming a candidate.' },
];

const tour = [
  ['phone-1-agenda.png', 'Agenda', 'Issues ranked by public priority'],
  ['phone-2-issuehub.png', 'Issue Hub', 'Live evidence and policy context'],
  ['phone-3-solution.png', 'Solution Post', 'A structured proposal against a public problem'],
  ['phone-4-watch.png', 'Feed', 'Civic media connected to action'],
  ['phone-5-politician.png', 'Public Officials', 'Promises made, kept, and broken'],
  ['phone-6-askdata.png', 'Civic AI Guide', 'Answers grounded in the record'],
  ['phone-7-advisor.png', 'Solutions Advisor', 'Evidence and precedent for stronger proposals'],
  ['phone-8-runforoffice.png', 'Run for Office', 'The paperwork, not the platform'],
];

export default function AboutPage() {
  return (
    <main className="about-landing">
      <section className="about-hero">
        <div className="about-wrap about-hero__inner">
          <div className="about-kicker"><span />Open source &middot; Nonpartisan &middot; Built in public</div>
          <h1>Let&apos;s Fix <em>America</em></h1>
          <p className="about-hero__tag">Harnessing the power of AI - for the People.</p>
          <p className="about-hero__sub">See the data. Share your voice. Propose the fix. Hold them to it.</p>
          <div className="about-actions">
            <Link className="about-button about-button--light" to="/">Explore the live feed</Link>
            <a className="about-button about-button--outline" href="https://github.com/wethepeople-place/WeThePeople" target="_blank" rel="noreferrer">View the open-source code</a>
          </div>
        </div>
      </section>

      <section className="about-intro">
        <div className="about-wrap">
          <div className="about-video-placeholder" aria-label="WeThePeople introduction video coming soon">
            <span className="about-video-placeholder__play" aria-hidden="true">Play</span>
            <strong>Watch the introduction</strong>
            <small>A short look at what we are building and why - coming soon</small>
          </div>
          <p className="about-mission">Every generation gets new tools. This one is ours: <strong>WeThePeople</strong>, using public data and AI to turn civic information into civic power - built in the open, for the People, not for profit or politics.</p>
        </div>
      </section>

      <section className="about-section about-section--border">
        <div className="about-wrap about-centered">
          <p className="about-eyebrow">The problem to the loop</p>
          <h2>We have data with no discourse, and discourse with no data.</h2>
          <p className="about-lede">Public information is scattered across agencies, filings, votes, contracts, and datasets. WeThePeople connects those records to the people, conversations, and actions they affect.</p>
          <div className="about-loop" aria-label="Data to accountability loop">
            {['Data', 'Solutions', 'Pressure', 'Accountability'].map((step, index) => (
              <React.Fragment key={step}>
                {index > 0 && <span className="about-loop__arrow" aria-hidden="true">&rarr;</span>}
                <span className="about-loop__step">{step}</span>
              </React.Fragment>
            ))}
          </div>
          <p className="about-ai-note"><strong>AI assists</strong> with sorting, explaining, drafting, and tracking - citizens remain responsible for the judgment.</p>
        </div>
      </section>

      <section className="about-section about-section--border">
        <div className="about-wrap">
          <p className="about-eyebrow">What it does</p>
          <h2>One civic platform, from evidence to action</h2>
          <div className="about-feature-grid">
            {features.map((feature) => (
              <article className="about-feature" key={feature.title}>
                <span className="about-feature__icon" aria-hidden="true">{feature.icon}</span>
                <h3>{feature.title}</h3>
                <p>{feature.body}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      <section className="about-section about-section--border">
        <div className="about-wrap">
          <p className="about-eyebrow">Product tour</p>
          <h2>See the idea in action</h2>
          <p className="about-lede">These early product screens helped define the platform. The live site has continued to grow, but the mission behind them has not changed.</p>
          <div className="about-tour-grid">
            {tour.map(([image, title, caption], index) => (
              <figure key={image}>
                <div className="about-tour-grid__image">
                  <span>{index + 1}</span>
                  <img src={`/about/${image}`} alt={`${title}: ${caption}`} loading="lazy" />
                </div>
                <figcaption><strong>{title}</strong><small>{caption}</small></figcaption>
              </figure>
            ))}
          </div>
        </div>
      </section>

      <section className="about-section about-section--stats">
        <div className="about-wrap about-centered">
          <p className="about-eyebrow">Built in the open</p>
          <h2>Nonpartisan and accountable by design</h2>
          <p className="about-lede">The platform is AGPL open source. Sources remain visible, important changes remain reviewable, and civic information is not ranked by which content makes people angriest.</p>
          <div className="about-stats">
            <div><strong>300k+</strong><span>public datasets to connect</span></div>
            <div><strong>535</strong><span>members of Congress to track</span></div>
            <div><strong>0</strong><span>political party endorsements</span></div>
            <div><strong>100%</strong><span>open-source code</span></div>
          </div>
        </div>
      </section>

      <section className="about-section about-join">
        <div className="about-wrap about-centered">
          <p className="about-eyebrow">Join us</p>
          <h2>Built by us. Strengthened by evidence.</h2>
          <p className="about-lede">The Constitution begins by naming its author. We take those words literally: citizens bring the questions and judgment; transparent tools help uncover the record.</p>
          <div className="about-actions">
            <Link className="about-button about-button--navy" to="/">Open WeThePeople</Link>
            <a className="about-button about-button--plain" href="https://github.com/wethepeople-place/WeThePeople" target="_blank" rel="noreferrer">Contribute on GitHub &rarr;</a>
          </div>
        </div>
      </section>
    </main>
  );
}

