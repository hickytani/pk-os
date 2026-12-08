# PK Store package foundation

PK Store is a read-only discovery and transaction-preview application. It
lists installed package records from `dpkg-query`, searches the currently
configured APT indexes with `apt-cache`, and shows candidate version and
repository metadata when available. APT's existing signed repository metadata
and trust configuration remain authoritative.

Install and remove buttons run `apt-get -s` simulations only. The UI labels
these as previews, displays the returned transaction, and clearly states that
package changes are disabled. The application does not run apt as root, change
system packages, bypass signatures or claim a package was installed. A narrow
PolicyKit-authorized helper, concurrency lock, cancellation and committed
transaction UI remain future work.
