// Step 1: pick or create a group, invite friends, and name the outing.

import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, useApi } from "../../api.js";
import { emptyReceipt } from "../../draft.js";
import { clearDraft } from "../../draftStore.js";
import { AvatarStack } from "../../components/Avatar.jsx";
import Button from "../../components/Button.jsx";
import Card from "../../components/Card.jsx";
import { TextInput } from "../../components/Field.jsx";
import { PeoplePicker } from "../../components/PersonChip.jsx";
import StepHeader, { StepFooter } from "../../components/StepHeader.jsx";
import { ErrorMessage, Loading } from "../../components/States.jsx";
import { useViewer } from "../../components/Viewer.jsx";
import { isMember, NOT_MEMBER_NOTE } from "../../viewer.js";

export default function StepGroup({ draft, setDraft, group, goTo }) {
  const navigate = useNavigate();
  const { viewerId } = useViewer();
  const editing = draft.editing ?? null;
  // Decision 104: you can only add an outing to a group you're in.
  const groups = useApi(viewerId === null || editing ? null : `/people/${viewerId}/groups`);
  const people = useApi(editing ? null : "/people");
  const [creating, setCreating] = useState(false);
  // Errors show after the first Next, then update as the fields change.
  const [tried, setTried] = useState(false);
  const found = {};
  if (draft.groupId === null) found.group = "Pick a group first";
  else if (group.data && !isMember(group.data.members, viewerId)) found.group = NOT_MEMBER_NOTE;
  if (draft.title.trim() === "") found.title = "Give the outing a name, like \"Sushi night\"";
  const errors = tried ? found : {};

  const pick = (id) => setDraft((d) => (d.groupId === id ? d : {
    // A new group has different people, so earlier payer and sharer taps can't carry over.
    ...d, groupId: id, receipts: [emptyReceipt()], current: 0,
  }));

  const next = () => {
    setTried(true);
    if (Object.keys(found).length === 0) goTo(2);
  };

  return (
    <div className="stack flow">
      <StepHeader step={1} title={editing ? "The outing" : "Who's this outing with?"} />

      {editing ? (
        // S-C: an edited outing stays in its group.
        <Card>
          <h2 className="heading">{group.data?.name ?? "Loading the group…"}</h2>
          <p className="muted small">An outing stays in the group it was added to.</p>
          {errors.group && <p className="field-error">{errors.group}</p>}
        </Card>
      ) : (
      <Card>
        <h2 className="heading">Pick a group</h2>
        {groups.loading && <Loading label="Loading groups…" />}
        {groups.error && <ErrorMessage message={groups.error} onRetry={groups.reload} />}
        {groups.data && groups.data.length === 0 && !creating && (
          <p className="muted">No groups yet. Create one to get started.</p>
        )}
        {groups.data && (
          <div className="options" role="radiogroup" aria-label="Groups">
            {groups.data.map((g) => (
              <button key={g.id} type="button" role="radio" aria-checked={draft.groupId === g.id}
                      className={`option ${draft.groupId === g.id ? "option-selected" : ""}`}
                      onClick={() => pick(g.id)}>
                <span className="option-title">{g.name}</span>
                <span className="muted small">
                  {g.members.length} {g.members.length === 1 ? "person" : "people"}
                </span>
              </button>
            ))}
          </div>
        )}
        {errors.group && <p className="field-error">{errors.group}</p>}
        {creating ? (
          <CreateGroup people={people} viewerId={viewerId} onCancel={() => setCreating(false)}
                       onCreated={(g) => { setCreating(false); groups.reload(); pick(g.id); }} />
        ) : (
          <Button variant="text" onClick={() => setCreating(true)}>+ Create a group</Button>
        )}
      </Card>
      )}

      {draft.groupId !== null && !editing && (
        <Members group={group} people={people} groupId={draft.groupId}
                 onInvited={() => { group.reload(); groups.reload(); }} />
      )}

      <Card>
        <h2 className="heading">What was the outing?</h2>
        <TextInput label="Name" value={draft.title} placeholder="Sushi night"
                   error={errors.title} onChange={(title) => setDraft((d) => ({ ...d, title }))} />
        <TextInput label="Date" type="date" optional value={draft.date}
                   onChange={(date) => setDraft((d) => ({ ...d, date }))} />
      </Card>

      <StepFooter>
        <Button variant="secondary" onClick={() => {
          clearDraft();
          navigate(editing ? `/outings/${editing.outingId}` : "/");
        }}>Cancel</Button>
        <Button onClick={next}>Next</Button>
      </StepFooter>
    </div>
  );
}

function CreateGroup({ people, viewerId, onCreated, onCancel }) {
  const [name, setName] = useState("");
  // You're in a group you create (decision 104), so you start picked.
  const [members, setMembers] = useState(viewerId === null ? [] : [viewerId]);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const create = async () => {
    if (name.trim() === "") return setError("Give the group a name");
    if (members.length === 0) return setError("Pick at least one person");
    setBusy(true);
    setError(null);
    try {
      onCreated(await api("/groups", { method: "POST", body: { name, member_ids: members } }));
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };

  return (
    <div className="subform">
      <TextInput label="Group name" value={name} onChange={setName} placeholder="Book club" autoFocus />
      <p className="field-label">Who's in it?</p>
      {people.loading && <Loading />}
      {people.error && <ErrorMessage message={people.error} onRetry={people.reload} />}
      {people.data && (
        <PeoplePicker people={people.data} selected={members} onChange={setMembers} label="Members" />
      )}
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="actions">
        <Button variant="text" onClick={onCancel}>Never mind</Button>
        <Button variant="secondary" onClick={create} disabled={busy}>
          {busy ? "Creating…" : "Create group"}
        </Button>
      </div>
    </div>
  );
}

function Members({ group, people, groupId, onInvited }) {
  const [invite, setInvite] = useState([]);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  if (group.loading && !group.data) return <Card><Loading label="Loading the group…" /></Card>;
  if (group.error) return <Card><ErrorMessage message={group.error} onRetry={group.reload} /></Card>;
  if (!group.data) return null;

  const memberIds = new Set(group.data.members.map((m) => m.id));
  const others = (people.data ?? []).filter((p) => !memberIds.has(p.id));

  const send = async () => {
    setBusy(true);
    setError(null);
    try {
      await api(`/groups/${groupId}/members`, { method: "POST", body: { person_ids: invite } });
      setInvite([]);
      onInvited();
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };

  return (
    <Card>
      <div className="row-between">
        <h2 className="heading">In {group.data.name}</h2>
        <AvatarStack people={group.data.members} />
      </div>
      <p className="muted small">{group.data.members.map((m) => m.name).join(", ")}</p>
      {others.length > 0 && (
        <>
          <p className="field-label">Invite friends</p>
          <PeoplePicker people={others} selected={invite} onChange={setInvite} label="Invite friends" />
          {error && <p className="field-error" role="alert">{error}</p>}
          {invite.length > 0 && (
            <Button variant="secondary" onClick={send} disabled={busy}>
              {busy ? "Inviting…" : `Invite ${invite.length} ${invite.length === 1 ? "friend" : "friends"}`}
            </Button>
          )}
        </>
      )}
    </Card>
  );
}
