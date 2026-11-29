import { useEffect, useRef, useState } from 'react';
import { Box, IconButton, Tooltip } from '@mui/material';
import InfoOutlinedIcon from '@mui/icons-material/InfoOutlined';
import { termHelp } from '../../utils/termHelp';

function InfoButton({ label, help }) {
  const [mode, setMode] = useState(null);
  const button = useRef(null);
  const content = useRef(null);

  // A tap can land on empty space without moving keyboard focus.
  useEffect(() => {
    if (mode !== 'clicked') return undefined;
    const dismissOutside = (event) => {
      if (!button.current?.contains(event.target) && !content.current?.contains(event.target)) setMode(null);
    };
    document.addEventListener('pointerdown', dismissOutside);
    return () => document.removeEventListener('pointerdown', dismissOutside);
  }, [mode]);

  return (
    <Tooltip arrow describeChild disableTouchListener enterDelay={0} open={Boolean(mode)}
      onOpen={() => setMode('preview')} onClose={() => setMode(null)}
      slotProps={{ tooltip: { sx: { maxWidth: 280, px: 1.5, py: 1, fontSize: 13, lineHeight: 1.45 } } }}
      title={(
        <span ref={content}>
          {help.meaning}
          <Box component="span" sx={{ display: 'block', mt: 0.5 }}><strong>Example</strong> · {help.example}</Box>
        </span>
      )}>
      <IconButton ref={button} size="small" aria-label={`Explain ${label}`}
        onClick={() => setMode((current) => current === 'clicked' ? null : 'clicked')}
        sx={{ width: 24, height: 24, p: 0.5, color: 'text.secondary', flexShrink: 0,
          '&.Mui-focusVisible': { outline: '2px solid', outlineColor: 'primary.main' } }}>
        <InfoOutlinedIcon sx={{ fontSize: 16 }} />
      </IconButton>
    </Tooltip>
  );
}

/** Keep the help button beside the label, including when the label itself sorts a table. */
export default function HelpLabel({ label, help = termHelp[label], children }) {
  if (!help) return children ?? label;
  return (
    <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.25, verticalAlign: 'middle' }}>
      {children ?? label}
      <InfoButton label={label} help={help} />
    </Box>
  );
}
