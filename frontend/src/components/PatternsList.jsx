import React from 'react';
import { Card, CardContent, Typography, List, ListItem, ListItemText, Chip, Alert } from '@mui/material';

function PatternsList({ patterns }) {
  return (
    <Card elevation={3} sx={{ mt: 3 }}>
      <CardContent>
        <Typography variant="h6" gutterBottom>📊 Discovered Patterns</Typography>
        <List>
          {patterns.length === 0 ? (
            <Alert severity="info">Discovering patterns... Please wait.</Alert>
          ) : (
            patterns.map((pattern, index) => (
              <ListItem key={index}>
                <ListItemText
                  primary={pattern.description}
                  secondary={`Confidence: ${(pattern.confidence * 100).toFixed(0)}% | Occurrences: ${pattern.count}`}
                />
                <Chip
                  label={`${pattern.accuracy.toFixed(0)}% accurate`}
                  size="small"
                  color={pattern.accuracy > 70 ? 'success' : 'warning'}
                />
              </ListItem>
            ))
          )}
        </List>
      </CardContent>
    </Card>
  );
}

export default PatternsList;
