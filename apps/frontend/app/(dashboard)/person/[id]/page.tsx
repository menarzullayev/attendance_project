export default function PersonPage({ params }: { params: { id: string } }): JSX.Element {
  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Person #{params.id}</h1>
        <p className="mt-2 text-muted-foreground">
          Profile + history — Phase 2 implementation pending (SAS-T-0301..0304)
        </p>
      </div>
    </div>
  );
}
