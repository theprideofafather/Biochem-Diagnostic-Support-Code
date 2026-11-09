// Users (WIREFRAMES §7, FR-ADM-1): create users, change a name or role, set a new password,
// deactivate or reactivate. Nobody is deleted, and the API refuses to leave no active admin (D-056).
// A mistyped email can be corrected while the account is unused; the API checks that (D-139).

import { useId, useState, type FormEvent } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "../../api/client";
import { useAuth } from "../../auth/AuthContext";
import type { Page, Role, UserAdmin } from "../../api/types";
import { useAnnounce } from "../../components/Announcer";
import { AddPanel, Refusal, SelectField, SubmitButton, TextField } from "../../components/Form";
import { Modal } from "../../components/Modal";
import { Pager, useOffset } from "../../components/Pager";
import { Empty, ErrorMessage, Loading } from "../../components/States";
import { formatDate } from "../../lib/format";

const PAGE_SIZE = 50;
export const ROLES: [Role, string][] = [["clinician", "Clinician"], ["lab_scientist", "Lab scientist"], ["admin", "Admin"]];
const roleName = (role: Role) => ROLES.find(([r]) => r === role)?.[1] ?? role;
const PASSWORD_HINT = "At least 12 characters.";
const EMAIL_HINT = "Can be corrected only if the account has never been used. Otherwise deactivate it and add a new user.";

export function UsersPage() {
  const [offset, goTo] = useOffset();
  const [editing, setEditing] = useState<UserAdmin | null>(null);
  const users = useQuery({
    queryKey: ["admin", "users", offset],
    queryFn: ({ signal }) => api<Page<UserAdmin>>(`/users?limit=${PAGE_SIZE}&offset=${offset}`, { signal }),
    placeholderData: keepPreviousData,
  });

  return (
    <>
      <h1 className="text-3xl font-bold tracking-tight">Users</h1>
      <p className="mt-1 max-w-[72ch] text-muted">Users are never deleted: deactivate an account to stop it signing in.</p>
      <AddUser />
      <div className="mt-6">
        {users.isPending && <Loading label="Loading users" />}
        {users.isError && <ErrorMessage error={users.error} retry={() => users.refetch()} />}
        {users.data && !users.data.items.length && <Empty title="No users" />}
        {users.data && users.data.items.length > 0 && (
          <div className="overflow-x-auto surface">
            <table className="w-full text-left">
              <thead className="border-b border-rule text-sm text-muted">
                <tr>
                  <th scope="col" className="px-4 py-2.5 font-semibold sm:px-5">Name</th>
                  <th scope="col" className="px-4 py-2.5 font-semibold">Email</th>
                  <th scope="col" className="px-4 py-2.5 font-semibold">Role</th>
                  <th scope="col" className="px-4 py-2.5 font-semibold">Status</th>
                  <th scope="col" className="px-4 py-2.5 font-semibold">Added</th>
                  <th scope="col" className="px-4 py-2.5 sm:pr-5"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {users.data.items.map((u) => (
                  <tr key={u.id} className={`border-b border-rule last:border-b-0 ${u.is_active ? "" : "text-muted"}`}>
                    <th scope="row" className="px-4 py-3 font-semibold sm:px-5">{u.full_name}</th>
                    <td className="px-4 py-3">{u.email}</td>
                    <td className="px-4 py-3">{roleName(u.role)}</td>
                    <td className="px-4 py-3">{u.is_active ? "Active" : "Deactivated"}</td>
                    <td className="px-4 py-3 tabular">{formatDate(u.created_at)}</td>
                    <td className="px-4 py-3 text-right sm:pr-5">
                      <button type="button" onClick={() => setEditing(u)} aria-label={`Edit ${u.full_name}`}
                              className="min-h-10 rounded-control border border-methylene px-3 text-sm font-bold text-methylene-deep hover:bg-methylene-wash">
                        Edit
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {users.data && <Pager label="Pages of users" offset={offset} total={users.data.total} pageSize={PAGE_SIZE} goTo={goTo} />}
      </div>
      <EditUser user={editing} onClose={() => setEditing(null)} />
    </>
  );
}

function AddUser() {
  const queryClient = useQueryClient();
  const announce = useAnnounce();
  const add = useMutation({
    mutationFn: (body: Record<string, string>) => api<UserAdmin>("/users", { method: "POST", json: body }),
    onSuccess: (created, _body) => {
      queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
      announce(`${created.full_name} added`);
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    add.mutate({
      full_name: String(data.get("full_name")).trim(), email: String(data.get("email")).trim(),
      role: String(data.get("role")), password: String(data.get("password")),
    }, { onSuccess: () => form.reset() });
  }

  return (
    <AddPanel title="Add a user">
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
        <TextField label="Full name" name="full_name" required maxLength={200} autoComplete="off" />
        <TextField label="Email" name="email" type="email" required maxLength={320} autoComplete="off" />
        <SelectField label="Role" name="role" options={ROLES} defaultValue="clinician" />
        <TextField label="Password" hint={PASSWORD_HINT} name="password" type="password" required minLength={12}
                   maxLength={1024} autoComplete="new-password" />
        <div className="sm:col-span-2">
          <SubmitButton pending={add.isPending}>Add user</SubmitButton>
          <Refusal error={add.error} />
        </div>
      </form>
    </AddPanel>
  );
}

function EditUser({ user, onClose }: { user: UserAdmin | null; onClose: () => void }) {
  const titleId = useId();
  const { user: me, signOut } = useAuth();
  const queryClient = useQueryClient();
  const announce = useAnnounce();
  const save = useMutation({
    mutationFn: (changes: Record<string, unknown>) => api<UserAdmin>(`/users/${user?.id}`, { method: "PATCH", json: changes }),
    onSuccess: (saved) => {
      queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
      announce(`${saved.full_name} saved`);
      close();
      // An admin who made themselves a clinician, or inactive, holds a session for a role they no
      // longer have; every admin page would now be refused (Gemini review 28, R28-02).
      if (saved.id === me?.id && (saved.role !== "admin" || !saved.is_active)) signOut("access_changed");
    },
  });

  function close() {
    save.reset();
    onClose();
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!user) return;
    const data = new FormData(event.currentTarget);
    // Only what changed is sent, so the audit log records exactly that (D-056).
    const changes: Record<string, unknown> = {};
    const name = String(data.get("full_name")).trim();
    if (name !== user.full_name) changes.full_name = name;
    const email = String(data.get("email")).trim().toLowerCase();
    if (email !== user.email) changes.email = email;
    if (data.get("role") !== user.role) changes.role = data.get("role");
    const active = data.get("is_active") === "on";
    if (active !== user.is_active) changes.is_active = active;
    // Not trimmed: a space is part of a password, as when the user was added and at sign-in (R28-02).
    const password = String(data.get("password") ?? "");
    if (password) changes.password = password;
    if (!Object.keys(changes).length) return close();
    save.mutate(changes);
  }

  return (
    <Modal open={user !== null} onClose={close} titleId={titleId}>
      {user && (
        <form onSubmit={submit} className="grid gap-4 p-6">
          <h2 id={titleId} className="text-lg font-bold">Edit {user.full_name}</h2>
          <p className="-mt-2 text-sm text-muted">{user.email}</p>
          <TextField label="Full name" name="full_name" defaultValue={user.full_name} required maxLength={200} autoFocus />
          <TextField label="Email" hint={EMAIL_HINT} name="email" type="email" defaultValue={user.email} required
                     maxLength={320} autoComplete="off" />
          <SelectField label="Role" name="role" options={ROLES} defaultValue={user.role} />
          <label className="flex min-h-10 items-center gap-2 font-semibold">
            <input type="checkbox" name="is_active" defaultChecked={user.is_active} className="size-5 accent-methylene" />
            Active: can sign in
          </label>
          <TextField label="New password" hint={`Leave empty to keep the current one. ${PASSWORD_HINT}`} name="password"
                     type="password" minLength={12} maxLength={1024} autoComplete="new-password" />
          <Refusal error={save.error} />
          <div className="flex flex-wrap justify-end gap-3">
            <button type="button" onClick={close} className="min-h-11 rounded-control border border-edge px-4 font-semibold hover:bg-mist">
              Cancel
            </button>
            <SubmitButton pending={save.isPending}>Save changes</SubmitButton>
          </div>
        </form>
      )}
    </Modal>
  );
}
