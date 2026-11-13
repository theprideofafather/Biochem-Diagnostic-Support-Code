// The "Page not found" screen.

import { Link } from "react-router";

import { Empty } from "../components/States";

/** An address with no page, including an unknown admin section. */
export function NotFound() {
  return (
    <>
      <h1 className="mb-6 text-3xl font-bold tracking-tight">Page not found</h1>
      <Empty title="There is no page at this address.">
        <Link to="/" className="font-semibold text-methylene-deep underline underline-offset-2">Go to the start page</Link>
      </Empty>
    </>
  );
}
