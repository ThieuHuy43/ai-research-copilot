"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { api, ApiError } from "@/lib/api";
import type { Project } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Alert, AlertDescription } from "@/components/ui/alert";

export default function HomePage() {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);

  const refresh = () => {
    api
      .listProjects()
      .then(setProjects)
      .catch((e) => setError(e instanceof ApiError ? e.message : "Failed to load projects"));
  };

  useEffect(refresh, []);

  return (
    <div className="mx-auto w-full max-w-5xl flex-1 px-6 py-10">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">AI Research Copilot</h1>
          <p className="text-sm text-muted-foreground">
            Upload papers, analyze the literature, and generate research ideas.
          </p>
        </div>
        <CreateProjectDialog open={dialogOpen} onOpenChange={setDialogOpen} onCreated={refresh} />
      </div>

      {error && (
        <Alert variant="destructive" className="mt-6">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <div className="mt-8 grid grid-cols-1 gap-4 sm:grid-cols-2">
        {projects === null && <p className="text-sm text-muted-foreground">Loading projects...</p>}
        {projects?.length === 0 && (
          <Card className="sm:col-span-2 border-dashed">
            <CardContent className="py-10 text-center text-sm text-muted-foreground">
              No projects yet. Create one to get started.
            </CardContent>
          </Card>
        )}
        {projects?.map((project) => (
          <Link key={project.id} href={`/projects/${project.id}`}>
            <Card className="h-full transition-colors hover:border-foreground/30">
              <CardHeader>
                <CardTitle>{project.name}</CardTitle>
                {project.research_topic && <CardDescription>{project.research_topic}</CardDescription>}
              </CardHeader>
              {project.description && (
                <CardContent>
                  <p className="line-clamp-3 text-sm text-muted-foreground">{project.description}</p>
                </CardContent>
              )}
            </Card>
          </Link>
        ))}
      </div>
    </div>
  );
}

function CreateProjectDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: () => void;
}) {
  const [name, setName] = useState("");
  const [topic, setTopic] = useState("");
  const [description, setDescription] = useState("");
  const [targetVenue, setTargetVenue] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    if (!name.trim()) {
      setError("Project name is required");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const project = await api.createProject({
        name,
        research_topic: topic,
        description,
        target_venue: targetVenue || null,
      });
      onOpenChange(false);
      setName("");
      setTopic("");
      setDescription("");
      setTargetVenue("");
      onCreated();
      window.location.href = `/projects/${project.id}`;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to create project");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogTrigger render={<Button>New Project</Button>} />
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Create a research project</DialogTitle>
          <DialogDescription>You can upload papers and start analysis right after.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-4 py-2">
          <div className="grid gap-2">
            <Label htmlFor="name">Project name</Label>
            <Input id="name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Efficient Transformers" />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="topic">Research topic</Label>
            <Input
              id="topic"
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              placeholder="Sparse attention for long-context models"
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="description">Description</Label>
            <Textarea
              id="description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="What is this project about?"
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="venue">Target venue (optional)</Label>
            <Input id="venue" value={targetVenue} onChange={(e) => setTargetVenue(e.target.value)} placeholder="NeurIPS" />
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
        </div>
        <DialogFooter>
          <Button onClick={submit} disabled={submitting}>
            {submitting ? "Creating..." : "Create Project"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
