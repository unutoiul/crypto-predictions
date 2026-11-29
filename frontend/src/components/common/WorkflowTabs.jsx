import { Box, Tabs, Tab } from '@mui/material';

export const tabId = (path) => `workflow-tab-${path.slice(1)}`;

/**
 * Numbered in reading order, with the same sequence for touch and keyboard navigation.
 * A step marked `extra` is a side room, not part of the sequence: it gets no number.
 */
export default function WorkflowTabs({ steps, currentPath, onNavigate }) {
  const numbered = steps.filter((step) => !step.extra);
  return (
    <Tabs value={currentPath} onChange={(event, path) => onNavigate(path)} variant="fullWidth" aria-label="Workflow steps"
      sx={{ bgcolor: 'background.default' }}>
      {steps.map(({ path, label, shortLabel, extra }, index) => (
        <Tab key={path} id={tabId(path)} value={path} aria-controls="workflow-panel"
          aria-label={extra ? label : `Step ${index + 1} of ${numbered.length}, ${label}`}
          sx={{
            flexDirection: { xs: 'column', sm: 'row' }, gap: { xs: 0.5, sm: 1 },
            justifyContent: { xs: extra ? 'center' : 'flex-start', sm: 'center' },
            minWidth: 0, maxWidth: 'none', minHeight: { xs: 60, sm: 52 }, px: { xs: 0.5, sm: 1.5 }, py: 1,
            fontSize: { xs: '0.75rem', sm: '0.875rem' }, textTransform: 'none', letterSpacing: 'normal',
            '&.Mui-selected .step-number': { bgcolor: 'primary.main', color: 'primary.contrastText', borderColor: 'primary.main' },
          }}
          label={(
            <>
              {!extra && (
                <Box component="span" className="step-number" aria-hidden="true" sx={{
                  display: 'inline-grid', placeItems: 'center', flexShrink: 0, width: 22, height: 22,
                  border: '1px solid', borderRadius: '50%', fontSize: 12, fontWeight: 600,
                }}>{index + 1}</Box>
              )}
              <Box component="span" sx={{ display: { xs: 'none', sm: 'inline' } }}>{label}</Box>
              <Box component="span" sx={{ display: { sm: 'none' } }}>{shortLabel || label}</Box>
            </>
          )}
        />
      ))}
    </Tabs>
  );
}
