CREATE TABLE tasks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title varchar(200) NOT NULL CHECK (length(btrim(title)) >= 1),
    description text,
    status text NOT NULL DEFAULT 'todo' CHECK (status IN ('todo','in_progress','done','cancelled')),
    priority text NOT NULL DEFAULT 'medium' CHECK (priority IN ('low','medium','high','critical')),
    assignee_id uuid REFERENCES users(id),
    creator_id uuid NOT NULL REFERENCES users(id),
    due_date date,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    deleted_at timestamptz,
    FOREIGN KEY (project_id,assignee_id) REFERENCES project_members(project_id,user_id)
        DEFERRABLE INITIALLY DEFERRED
);
CREATE INDEX tasks_by_status ON tasks(project_id, status);
CREATE INDEX tasks_by_assignee ON tasks(assignee_id);
CREATE INDEX tasks_feed ON tasks(project_id, created_at DESC, id) WHERE deleted_at IS NULL;

CREATE TABLE comments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id uuid NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    author_id uuid NOT NULL REFERENCES users(id),
    body varchar(2000) NOT NULL CHECK (length(btrim(body)) >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX comments_by_task ON comments(task_id, created_at, id);
