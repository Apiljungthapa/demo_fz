/** Who makes this software, in small text at the bottom of every page. Only the company's name is a link. */
export function PoweredBy() {
  return (
    <div className="powered-by">
      <span>
        <strong>FORTHPOS</strong> by{" "}
        <a href="https://forthzen.com/" target="_blank" rel="noopener">
          FORTHGEN TECHNOLOGY
        </a>
      </span>
      <span>One Platform. Every Transaction.</span>
      <small>POS · Inventory · Billing · Reports · Hotel Management</small>
    </div>
  );
}
