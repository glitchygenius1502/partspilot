/**
 * The scrolling body under a PageHeader. It lines up with the header's title (the same inset), uses
 * the width for tables and charts, and stops growing on very large screens. Long text inside sets
 * its own line length (`max-w-prose` and friends), so pages stay readable at any width.
 */
export const PAGE_BODY = "w-full max-w-[1920px] px-5 py-6"
