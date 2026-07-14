import React, { useState, useEffect, useRef, useCallback } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { remark } from 'remark';
import stripMarkdown from 'strip-markdown';
import { Box, Map, Zap, Settings, Database, HardDrive, Layers, Shield, FileDown } from 'lucide-react';
import { Message, ChatMessage, ContentBlock, TextContent, ToolUseContent, ToolResultContent, ImageContent, LineageData, LineageNode } from '../types/chat';
import { sendMessage } from '../services/chatService';
import { CollapsibleToolCall, ToolsSection, CollapsibleImage, CollapsibleValidationReport, VDSProfileSelector, ThinkingPanel, SettingsModal, ConversationSidebar, ExportDialog, ValidatorFlaggedPanel } from '../components';
import { SystemStatusPanel } from '../components/SystemStatusPanel';
import { getConversation } from '../services/conversationService';

import { VisualizationPanel } from '../components/VisualizationPanel';
import { MapPanel } from '../components/MapPanel';
import { ScaleOutPanel } from '../components/ScaleOutPanel';
import { LineagePanel } from '../components/LineagePanel';
import { ResizableSplitter } from '../components/ResizableSplitter';
import { SliceData } from '../components/3d/SeismicCanvas';
import { SurveyBounds } from '../components/3d/SliceControls';

// Type for right panel view mode
type RightPanelView = 'none' | '3d' | 'map' | 'scaleout' | 'lineage';

// API base URL
const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export default function ChatPage() {
  // Conversation state
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [isSidebarOpen, setIsSidebarOpen] = useState(true);

  const [messages, setMessages] = useState<Message[]>([]);
  const [dataSourceMode, setDataSourceMode] = useState<'osdu' | 'local' | 'mixed'>(() => {
    return (localStorage.getItem('geoagent_data_source_mode') as 'osdu' | 'local' | 'mixed') || 'osdu';
  });
  const [showModeDropdown, setShowModeDropdown] = useState(false);
  // Render ChatPage (silent)
  const [input, setInput] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [currentResponse, setCurrentResponse] = useState('');
  const [toolCalls, setToolCalls] = useState<Array<{ id: string; name: string; input: any; status: string; startTime?: number; preview?: string }>>([]);
  const [currentThinking, setCurrentThinking] = useState('');
  const [isThinking, setIsThinking] = useState(false);
  const [thinkingPhase, setThinkingPhase] = useState<'initial' | 'analyzing_results'>('initial');
  const [allThinking, setAllThinking] = useState<string[]>([]);  // Accumulate all thinking phases
  const [responseStartTime, setResponseStartTime] = useState<number | null>(null);
  const [elapsedTime, setElapsedTime] = useState(0);
  const [isStatusPanelOpen, setIsStatusPanelOpen] = useState(false);
  const [llmStatus, setLlmStatus] = useState<'green' | 'amber' | 'red' | 'unknown'>('unknown');
  const [isVizPanelOpen, setIsVizPanelOpen] = useState(false);
  const [isMapPanelOpen, setIsMapPanelOpen] = useState(false);
  const [isScaleOutPanelOpen, setIsScaleOutPanelOpen] = useState(false);
  const [isLineagePanelOpen, setIsLineagePanelOpen] = useState(false);
  const [liveLineageData, setLiveLineageData] = useState<LineageData | null>(null);
  const [isSettingsModalOpen, setIsSettingsModalOpen] = useState(false);

  // Allow child components (e.g. OSDUActivityTab disabled-state CTA) to open
  // the settings modal without passing a callback through the panel hierarchy.
  useEffect(() => {
    const handler = () => setIsSettingsModalOpen(true);
    window.addEventListener('openSettings', handler);
    return () => window.removeEventListener('openSettings', handler);
  }, []);
  const [isExportDialogOpen, setIsExportDialogOpen] = useState(false);
  const [activeConversationTitle, setActiveConversationTitle] = useState('Interpretation');
  const [rightPanelWidth, setRightPanelWidth] = useState(50); // percentage
  const [rightPanelView, setRightPanelView] = useState<RightPanelView>('none');
  const [activeSlices, setActiveSlices] = useState<SliceData[]>([]);

  // Interactive slice navigation state
  const [surveyBounds, setSurveyBounds] = useState<SurveyBounds | null>(null);
  const [isLoadingSlice, setIsLoadingSlice] = useState(false);
  const [activeSliceType, setActiveSliceType] = useState<'inline' | 'crossline' | 'time' | null>(null);
  const [wellOverlay, setWellOverlay] = useState<{
    wellName: string | null;
    showTops: boolean;
    logCurveName: string | null;
    availableCurves: string[];
  }>({ wellName: null, showTops: false, logCurveName: null, availableCurves: [] });
  const [currentSurveyId, setCurrentSurveyId] = useState<string | null>(null);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const lastScrolledMessageId = useRef<string | null>(null);
  const sliceExtractionAbortController = useRef<AbortController | null>(null);
  const chatAbortController = useRef<AbortController | null>(null);
  const sliceExtractionTimeout = useRef<ReturnType<typeof setTimeout> | null>(null);
  const activeSlicesRef = useRef<SliceData[]>([]); // Keep ref in sync with state

  // Load conversation messages when switching conversations
  const handleSelectConversation = async (convId: string) => {
    if (convId === activeConversationId) return;
    setActiveConversationId(convId);
    setMessages([]);
    setCurrentResponse('');
    setToolCalls([]);
    setActiveSlices([]);
    try {
      const detail = await getConversation(convId);
      const loadedMessages: Message[] = detail.messages.map((m) => ({
        id: m.id,
        role: m.role,
        content: m.content,
        timestamp: new Date(m.created_at),
        model: m.model,
      }));
      setMessages(loadedMessages);
      if (detail.title) setActiveConversationTitle(detail.title);
    } catch (err) {
      console.error('Failed to load conversation:', err);
    }
  };

  const handleNewConversation = (convId: string) => {
    setActiveConversationId(convId);
    setMessages([]);
    setCurrentResponse('');
    setToolCalls([]);
    setActiveSlices([]);
  };

  const handleDeleteConversation = (convId: string) => {
    if (convId === activeConversationId) {
      setActiveConversationId(null);
      setMessages([]);
    }
  };

  const handleDeleteAllConversations = () => {
    setActiveConversationId(null);
    setMessages([]);
    setCurrentResponse('');
    setToolCalls([]);
    setActiveSlices([]);
    setIsLineagePanelOpen(false);
  };

  // Process messages to extract 3D slices
  // CRITICAL: This useEffect should NOT run if we have interactive slices and messages haven't changed
  useEffect(() => {
    const slices: SliceData[] = [];

    messages.forEach(msg => {
      if (msg.role !== 'assistant') return;
      if (!Array.isArray(msg.content)) {
        console.log('[DEBUG] Message content is not array:', { msgId: msg.id, contentType: typeof msg.content });
        return;
      }
      
      console.log('[DEBUG] Processing message for slices:', {
        msgId: msg.id,
        contentLength: msg.content.length,
        contentTypes: msg.content.map((b: any) => b.type),
        imageBlocks: msg.content.filter((b: any) => b.type === 'image').length
      });

      // Look for image blocks and corresponding metadata
      for (let i = 0; i < msg.content.length; i++) {
        const block = msg.content[i];

        if (block.type === 'image') {
          const imgBlock = block as ImageContent;
          // Try to find metadata - search forward, backward, and entire message
          let metadata: any = null;

          // Helper function to try parsing JSON from a text block
          const tryParseMetadata = (text: string): any => {
            if (!text || typeof text !== 'string') return null;
            
            // Skip non-JSON text
            const trimmed = text.trim();
            if (!trimmed.startsWith('{')) return null;

            try {
              // Extract just the JSON object (handle trailing content after JSON)
              let braceCount = 0;
              let jsonEndIndex = -1;
              for (let j = 0; j < text.length; j++) {
                if (text[j] === '{') braceCount++;
                if (text[j] === '}') {
                  braceCount--;
                  if (braceCount === 0) {
                    jsonEndIndex = j + 1;
                    break;
                  }
                }
              }

              const jsonText = jsonEndIndex > 0 ? text.substring(0, jsonEndIndex) : text;
              
              // Sanitize NaN/Infinity for JS JSON.parse
              const sanitizedText = jsonText
                .replace(/\bNaN\b/g, 'null')
                .replace(/\bInfinity\b/g, 'null')
                .replace(/-Infinity\b/g, 'null');

              const parsed = JSON.parse(sanitizedText);
              
              // Check if this looks like our metadata
              if (parsed && (parsed.survey_id || parsed.inline_number || parsed.crossline_number || parsed.time_value)) {
                return parsed;
              }
            } catch (e) {
              // Not valid JSON or not our metadata format
            }
            return null;
          };

          // Strategy 1: Search forward (next few blocks)
          for (let offset = 1; offset <= 3; offset++) {
            if (i + offset < msg.content.length) {
              const nextBlock = msg.content[i + offset];
              // Scanning for metadata (silent)

              if (nextBlock.type === 'text') {
                const text = (nextBlock as TextContent).text;
                metadata = tryParseMetadata(text);
                if (metadata) {
                  // Metadata found (silent)
                  break;
                }
              }
            }
          }

          // Strategy 2: If not found forward, search backward
          if (!metadata) {
            for (let offset = 1; offset <= 3; offset++) {
              if (i - offset >= 0) {
                const prevBlock = msg.content[i - offset];
                console.log(`Scanning backward offset ${offset} for image at ${i}: type=${prevBlock.type}`);

                if (prevBlock.type === 'text') {
                  const text = (prevBlock as TextContent).text;
                  metadata = tryParseMetadata(text);
                  if (metadata) {
                    // Metadata found (silent)
                    break;
                  }
                }
              }
            }
          }

          // Strategy 3: Search entire message for any metadata (fallback)
          if (!metadata) {
            console.log('[DEBUG] Searching entire message for metadata...', {
              imageIndex: i,
              contentLength: msg.content.length,
              contentTypes: msg.content.map((b: any, idx: number) => ({ idx, type: b.type }))
            });
            for (let j = 0; j < msg.content.length; j++) {
              if (j === i) continue; // Skip the image block itself
              const otherBlock = msg.content[j];
              console.log(`[DEBUG] Checking block ${j}: type=${otherBlock.type}`);
              if (otherBlock.type === 'text') {
                const text = (otherBlock as TextContent).text;
                console.log(`[DEBUG] Text block ${j} length: ${text.length}, starts with {?: ${text.trim().startsWith('{')}, preview: ${text.substring(0, 200)}`);
                metadata = tryParseMetadata(text);
                if (metadata) {
                  console.log(`[DEBUG] ✓ Found metadata in text block ${j}`, metadata);
                  break;
                } else {
                  console.log(`[DEBUG] ✗ Failed to parse metadata from text block ${j}`);
                }
              } else if (otherBlock.type === 'tool_result') {
                // Check tool_result content for metadata
                const toolResult = otherBlock as ToolResultContent;
                console.log(`[DEBUG] Checking tool_result block ${j}, content type: ${Array.isArray(toolResult.content) ? 'array' : typeof toolResult.content}`);
                if (Array.isArray(toolResult.content)) {
                  for (const item of toolResult.content) {
                    if (item.type === 'text' && typeof item.text === 'string') {
                      console.log(`[DEBUG] Checking tool_result text item, length: ${item.text.length}`);
                      metadata = tryParseMetadata(item.text);
                      if (metadata) {
                        console.log(`[DEBUG] ✓ Found metadata in tool_result block ${j}`, metadata);
                        break;
                      }
                    }
                  }
                } else if (typeof toolResult.content === 'string') {
                  console.log(`[DEBUG] Checking tool_result string content, length: ${toolResult.content.length}`);
                  metadata = tryParseMetadata(toolResult.content);
                  if (metadata) {
                    console.log(`[DEBUG] ✓ Found metadata in tool_result string`, metadata);
                    break;
                  }
                }
                if (metadata) break;
              }
            }
          }

          if (metadata) {
            // Map seismic coordinates to 3D world
            // Volve Survey Center Approximation:
            let position: [number, number, number] = [0, 0, 0];
            let rotation: [number, number, number] = [0, 0, 0];
            let dimensions: [number, number] = [500, 500]; // Default size

            let sliceType: 'inline' | 'crossline' | 'time' | undefined;
            let sliceValue: number | undefined;

            // Determine slice type first
            if (metadata.inline_number) {
              sliceType = 'inline';
              sliceValue = metadata.inline_number;
            } else if (metadata.crossline_number) {
              sliceType = 'crossline';
              sliceValue = metadata.crossline_number;
            } else if (metadata.time_value) {
              sliceType = 'time';
              sliceValue = metadata.time_value;
            }

            // Extract ranges from metadata (these come from the VDS extraction)
            const metaInlineRange = metadata.inline_range && Array.isArray(metadata.inline_range) && metadata.inline_range.length >= 2 
              ? metadata.inline_range : null;
            const metaCrosslineRange = metadata.crossline_range && Array.isArray(metadata.crossline_range) && metadata.crossline_range.length >= 2 
              ? metadata.crossline_range : null;
            const metaTimeRange = metadata.time_range && Array.isArray(metadata.time_range) && metadata.time_range.length >= 2 
              ? metadata.time_range 
              : (metadata.sample_range && Array.isArray(metadata.sample_range) && metadata.sample_range.length >= 2 ? metadata.sample_range : null);
            
            // Calculate center points - PRIORITY: metadata ranges > surveyBounds > slice value itself
            let inlineCenter = metaInlineRange 
              ? (metaInlineRange[0] + metaInlineRange[1]) / 2 
              : (surveyBounds ? (surveyBounds.inline.min + surveyBounds.inline.max) / 2 : (metadata.inline_number || 0));
            
            let crosslineCenter = metaCrosslineRange 
              ? (metaCrosslineRange[0] + metaCrosslineRange[1]) / 2 
              : (surveyBounds ? (surveyBounds.crossline.min + surveyBounds.crossline.max) / 2 : (metadata.crossline_number || 0));
            
            let timeCenter = metaTimeRange 
              ? (metaTimeRange[0] + metaTimeRange[1]) / 2 
              : (surveyBounds ? (surveyBounds.time.min + surveyBounds.time.max) / 2 : (metadata.time_value || 0));

            // Calculate dimensions from metadata ranges, surveyBounds, or defaults
            const inlineSpan = metaInlineRange ? metaInlineRange[1] - metaInlineRange[0] 
              : (surveyBounds ? surveyBounds.inline.max - surveyBounds.inline.min : 500);
            const crosslineSpan = metaCrosslineRange ? metaCrosslineRange[1] - metaCrosslineRange[0] 
              : (surveyBounds ? surveyBounds.crossline.max - surveyBounds.crossline.min : 500);
            const rawTimeSpan = metaTimeRange ? metaTimeRange[1] - metaTimeRange[0] 
              : (surveyBounds ? surveyBounds.time.max - surveyBounds.time.min : 500);

            // Scale time/depth axis to be more proportional to inline/crossline
            // Without this, time (0-9000ms) would dominate inline/crossline (640, 440)
            // This makes vertical slices look more natural instead of extremely tall/thin
            const TIME_SCALE = 0.1; // Scale time axis to 10% - makes 9000 become 900
            const timeSpan = rawTimeSpan * TIME_SCALE;

            // Calculate world dimensions based on slice type
            if (sliceType === 'inline') {
              dimensions = [crosslineSpan, timeSpan]; // timeSpan already scaled
            } else if (sliceType === 'crossline') {
              dimensions = [inlineSpan, timeSpan]; // timeSpan already scaled
            } else if (sliceType === 'time') {
              dimensions = [inlineSpan, crosslineSpan]; // No time involved
            }

            console.log('[DEBUG] Slice creation:', {
              sliceType,
              sliceValue: metadata.inline_number || metadata.crossline_number || metadata.time_value,
              inlineSpan, crosslineSpan, rawTimeSpan, timeSpan,
              dimensions
            });

            if (metadata.inline_number) {
              // Inline slice - position relative to center
              position = [metadata.inline_number - inlineCenter, 0, 0];
              rotation = [0, Math.PI / 2, 0]; // Rotate 90 deg around Y
              sliceType = 'inline';
              sliceValue = metadata.inline_number;
            } else if (metadata.crossline_number) {
              // Crossline slice - position relative to center
              position = [0, 0, metadata.crossline_number - crosslineCenter];
              rotation = [0, 0, 0]; // Facing Z
              sliceType = 'crossline';
              sliceValue = metadata.crossline_number;
            } else if (metadata.time_value) {
              // Time slice - position relative to center
              // Apply same TIME_SCALE to position for consistency
              // Y is negative because depth/time increases downward
              position = [0, -(metadata.time_value - timeCenter) * TIME_SCALE, 0];
              rotation = [-Math.PI / 2, 0, 0]; // Rotate to lay flat
              sliceType = 'time';
              sliceValue = metadata.time_value;
            }

            // Adding slice (silent)
            slices.push({
              id: `slice-${msg.id}-${i}`,
              imageUrl: `data:${imgBlock.source.media_type};base64,${imgBlock.source.data}`,
              position,
              rotation,
              dimensions,
              sliceType,
              sliceValue
            });
          } else {
            // Image block found but no metadata available - skipping (this is normal for non-seismic images)
            // DON'T add slices without metadata - they cause issues and can't be properly positioned
            // Only add slices if we can determine their type and position
          }
        }
      }
    });

    // Only update if slices have changed (compare IDs)
    // Use ref to get latest state (avoid stale closure from useEffect dependency)
    const currentActiveSlices = activeSlicesRef.current.length > 0 ? activeSlicesRef.current : activeSlices;
    
    // Check if we have interactive slices that should be preserved
    const interactiveSlices = currentActiveSlices.filter(s => s.id.startsWith('interactive-'));
    const interactiveTypes = new Set(interactiveSlices.map(s => s.sliceType).filter(Boolean));
    
    // SIMPLE RULE: If interactive slices exist, KEEP THEM and only add non-conflicting chat slices
    if (interactiveSlices.length > 0) {
      // Filter chat slices to only keep those that DON'T conflict with interactive slices
      const nonConflictingChatSlices = slices.filter(s => 
        s.sliceType && !interactiveTypes.has(s.sliceType)
      );
      
      // Merge: interactive slices + non-conflicting chat slices
      const mergedSlices = [...interactiveSlices, ...nonConflictingChatSlices];
      
      // Only update if the merged result is different from current
      const mergedIds = mergedSlices.map(s => s.id).sort().join(',');
      const currentIds = currentActiveSlices.map(s => s.id).sort().join(',');
      
      if (mergedIds !== currentIds) {
        console.log(`[Slice Merge] Interactive: ${interactiveSlices.length}, Non-conflicting chat: ${nonConflictingChatSlices.length}`);
        setActiveSlices(mergedSlices);
        activeSlicesRef.current = mergedSlices;
      }
      return; // Done - interactive slices take precedence
    }
    
    // No interactive slices - use chat slices directly
    const newIds = slices.map(s => s.id).sort().join(',');
    const oldIds = currentActiveSlices.map(s => s.id).sort().join(',');
    const shouldUpdate = newIds !== oldIds;
    
    if (shouldUpdate) {
      // No interactive slices exist - simply use chat slices
      console.log(`[Slice Update] Setting ${slices.length} chat slices`);
      setActiveSlices(slices);
      activeSlicesRef.current = slices;
      
      // Auto-open viz panel if new slices appear (but don't override map view)
      if (slices.length > 0 && !isVizPanelOpen && rightPanelView !== 'map') {
        setIsVizPanelOpen(true);
        setRightPanelView('3d');
      }

      // Extract survey ID and bounds from slice metadata for interactive navigation
      if (slices.length > 0) {
        // Extract slice values from the newly parsed slices
        const sliceValues = extractSliceValues(slices);
        
        // Try to extract bounds from slice metadata (if available)
        type ExtractedBounds = {
          inline_range?: number[];
          crossline_range?: number[];
          time_range?: number[];
          sample_interval?: number;
          vertical_domain?: string;
        };
        let extractedBounds: ExtractedBounds | null = null;
        
        // Search messages for metadata with bounds information
        for (const msg of messages) {
          if (msg.role !== 'assistant' || !Array.isArray(msg.content)) continue;
          for (const block of msg.content) {
            if (block.type === 'text') {
              const text = (block as TextContent).text;
              try {
                // Try to parse as JSON
                if (text.trim().startsWith('{')) {
                  const braceCount = text.split('{').length - text.split('}').length;
                  if (braceCount === 0) {
                    const parsed = JSON.parse(text);
                    // Check if this has bounds information
                    if (parsed.inline_range || parsed.crossline_range || parsed.dimensions) {
                      extractedBounds = {
                        inline_range: parsed.inline_range || (parsed.dimensions ? [parsed.dimensions.inline_min || 0, parsed.dimensions.inline_max || 100] : undefined),
                        crossline_range: parsed.crossline_range || (parsed.dimensions ? [parsed.dimensions.crossline_min || 0, parsed.dimensions.crossline_max || 100] : undefined),
                        time_range: parsed.time_range || parsed.sample_range || (parsed.dimensions ? [parsed.dimensions.sample_min || 0, parsed.dimensions.sample_max || 1000] : undefined),
                        sample_interval: parsed.sample_interval || parsed.dimensions?.sample_interval || 4,
                        vertical_domain: parsed.vertical_domain || parsed.dimensions?.vertical_domain || 'time'
                      };
                      console.log('Found bounds in slice metadata:', extractedBounds);

                      // Detect well overlay from metadata
                      if (parsed.formation_tops_count > 0) {
                        // Find well_name from tool_use blocks
                        for (const m of messages) {
                          if (m.role !== 'assistant' || !Array.isArray(m.content)) continue;
                          for (const block of m.content) {
                            if (block.type === 'tool_use' && block.name === 'extract_inline_image') {
                              const wn = (block as any).input?.well_name;
                              const lcn = (block as any).input?.log_curve_name;
                              if (wn) {
                                setWellOverlay((prev) => ({
                                  wellName: wn,
                                  showTops: true,
                                  logCurveName: lcn || null,
                                  availableCurves: prev.wellName === wn ? prev.availableCurves : [],
                                }));
                                console.log('Well overlay detected:', wn, lcn);
                              }
                            }
                          }
                        }
                      }
                      break;
                    }
                  }
                }
              } catch (e) {
                // Not JSON or parse error, continue
              }
            }
            if (extractedBounds) break;
          }
          if (extractedBounds) break;
        }
        
        let foundSurveyId: string | null = null;
        
        // Strategy 1: Extract survey_id from tool_use blocks (most reliable)
        for (const msg of messages) {
          if (msg.role !== 'assistant' || !Array.isArray(msg.content)) continue;
          for (const block of msg.content) {
            if (block.type === 'tool_use') {
              const toolBlock = block as ToolUseContent;
              // Check if this is an extraction tool
              if (toolBlock.name && (
                toolBlock.name.includes('extract_inline') || 
                toolBlock.name.includes('extract_crossline') || 
                toolBlock.name.includes('extract_timeslice')
              )) {
                const surveyId = toolBlock.input?.survey_id;
                if (surveyId && typeof surveyId === 'string') {
                  foundSurveyId = surveyId;
                  console.log('Found survey_id from tool_use:', surveyId);
                  break;
                }
              }
            }
          }
          if (foundSurveyId) break;
        }
        
        // Strategy 2: Extract from text blocks (JSON metadata)
        if (!foundSurveyId) {
          for (const msg of messages) {
            if (msg.role !== 'assistant' || !Array.isArray(msg.content)) continue;
            for (const block of msg.content) {
              if (block.type === 'text') {
                const text = (block as TextContent).text;
                if (text.includes('"survey_id"')) {
                  try {
                    const match = text.match(/"survey_id"\s*:\s*"([^"]+)"/);
                    if (match && match[1]) {
                      foundSurveyId = match[1];
                      console.log('Found survey_id from text block:', foundSurveyId);
                      break;
                    }
                  } catch (e) {
                    // ignore
                  }
                }
              }
            }
            if (foundSurveyId) break;
          }
        }
        
        // If we found bounds in metadata, use them directly
        if (extractedBounds && extractedBounds.inline_range && extractedBounds.crossline_range && extractedBounds.time_range) {
          console.log('Using bounds from slice metadata');
          const bounds: SurveyBounds = {
            surveyId: foundSurveyId || 'unknown',
            inline: {
              min: extractedBounds.inline_range[0],
              max: extractedBounds.inline_range[1],
              current: sliceValues.inline ?? Math.floor((extractedBounds.inline_range[0] + extractedBounds.inline_range[1]) / 2),
              step: 1
            },
            crossline: {
              min: extractedBounds.crossline_range[0],
              max: extractedBounds.crossline_range[1],
              current: sliceValues.crossline ?? Math.floor((extractedBounds.crossline_range[0] + extractedBounds.crossline_range[1]) / 2),
              step: 1
            },
            time: {
              min: extractedBounds.time_range[0],
              max: extractedBounds.time_range[1],
              current: sliceValues.time ?? Math.floor((extractedBounds.time_range[0] + extractedBounds.time_range[1]) / 2),
              step: extractedBounds.sample_interval || 4
            },
            timeUnit: (extractedBounds.vertical_domain || 'time').toLowerCase() === 'depth' ? 'm' : 'ms'
          };
          setSurveyBounds(bounds);
          if (foundSurveyId && foundSurveyId !== currentSurveyId) {
            setCurrentSurveyId(foundSurveyId);
          }
        }
        // If we found a survey ID but no bounds in metadata, fetch from API
        else if (foundSurveyId) {
          if (foundSurveyId !== currentSurveyId) {
            console.log('Setting survey ID:', foundSurveyId);
            setCurrentSurveyId(foundSurveyId);
            // Fetch survey bounds for slider controls with actual slice values
            fetchSurveyBounds(foundSurveyId, sliceValues);
          } else if (surveyBounds) {
            // Survey ID already set, but update bounds with new slice values
            console.log('Updating survey bounds with new slice values:', sliceValues);
            setSurveyBounds(prev => {
              if (!prev) return prev;
              return {
                ...prev,
                inline: sliceValues.inline !== undefined ? { ...prev.inline, current: sliceValues.inline } : prev.inline,
                crossline: sliceValues.crossline !== undefined ? { ...prev.crossline, current: sliceValues.crossline } : prev.crossline,
                time: sliceValues.time !== undefined ? { ...prev.time, current: sliceValues.time } : prev.time,
              };
            });
          }
        } else {
          console.warn('Could not extract survey_id from messages - slice controls may not work');
        }
      }
    }
  }, [messages]);
  
  // Keep ref in sync with state to avoid stale closure issues in useEffect
  useEffect(() => {
    activeSlicesRef.current = activeSlices;
  }, [activeSlices]);

  // Helper function to extract slice values from active slices
  const extractSliceValues = useCallback((slices: SliceData[]): {
    inline?: number;
    crossline?: number;
    time?: number;
  } => {
    const values: { inline?: number; crossline?: number; time?: number } = {};
    
    // Find the most recent slice of each type (last one wins)
    for (let i = slices.length - 1; i >= 0; i--) {
      const slice = slices[i];
      if (slice.sliceType && slice.sliceValue !== undefined) {
        if (slice.sliceType === 'inline' && values.inline === undefined) {
          values.inline = slice.sliceValue;
        } else if (slice.sliceType === 'crossline' && values.crossline === undefined) {
          values.crossline = slice.sliceValue;
        } else if (slice.sliceType === 'time' && values.time === undefined) {
          values.time = slice.sliceValue;
        }
      }
    }
    
    return values;
  }, []);

  // Fetch survey bounds for interactive slice navigation
  const fetchSurveyBounds = useCallback(async (surveyId: string, initialValues?: { inline?: number; crossline?: number; time?: number }) => {
    try {
      console.log('Fetching survey bounds for:', surveyId, 'with initial values:', initialValues);
      const response = await fetch(`${API_BASE}/api/slices/bounds/${encodeURIComponent(surveyId)}`);
      if (!response.ok) {
        const errorText = await response.text();
        console.error(`Failed to fetch survey bounds (${response.status}): ${errorText}`);
        // Don't create fallback bounds - user wants actual metadata ranges
        return;
      }
      const data = await response.json();
      console.log('Survey bounds:', data);

      // Convert to SurveyBounds format
      // Use initial values if provided, otherwise use midpoints
      const bounds: SurveyBounds = {
        surveyId: data.survey_id,
        inline: {
          min: data.inline_min,
          max: data.inline_max,
          current: initialValues?.inline ?? Math.floor((data.inline_min + data.inline_max) / 2),
          step: 1
        },
        crossline: {
          min: data.crossline_min,
          max: data.crossline_max,
          current: initialValues?.crossline ?? Math.floor((data.crossline_min + data.crossline_max) / 2),
          step: 1
        },
        time: {
          min: data.time_min,
          max: data.time_max,
          current: initialValues?.time ?? Math.floor((data.time_min + data.time_max) / 2),
          step: Math.max(1, Math.round(data.sample_interval))
        },
        timeUnit: data.time_unit as 'ms' | 'm'
      };

      setSurveyBounds(bounds);
    } catch (error) {
      console.error('Error fetching survey bounds:', error);
      // Don't create fallback bounds - user wants actual metadata ranges
    }
  }, []);

  // Handle interactive slice change from sliders
  // overlayOverride: pass directly when called from onWellOverlayChange to avoid stale closure
  const handleSliceChange = useCallback(async (type: 'inline' | 'crossline' | 'time', value: number, overlayOverride?: typeof wellOverlay) => {
    if (!currentSurveyId) {
      console.warn('No survey ID for slice change');
      return;
    }

    // Cancel any pending request
    if (sliceExtractionAbortController.current) {
      sliceExtractionAbortController.current.abort();
      sliceExtractionAbortController.current = null;
    }

    // Clear any pending debounce timeout
    if (sliceExtractionTimeout.current) {
      clearTimeout(sliceExtractionTimeout.current);
      sliceExtractionTimeout.current = null;
    }

    // Debounce: wait 300ms before making the request
    // This prevents rapid-fire requests when dragging the slider
    return new Promise<void>((resolve) => {
      sliceExtractionTimeout.current = setTimeout(async () => {
        console.log(`Slice change: ${type} = ${value} for ${currentSurveyId}`);
        setIsLoadingSlice(true);
        setActiveSliceType(type);

        // Create new AbortController for this request
        const abortController = new AbortController();
        sliceExtractionAbortController.current = abortController;

        try {
          const response = await fetch(`${API_BASE}/api/slices/extract`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify((() => {
              const ov = overlayOverride ?? wellOverlay;
              return {
                survey_id: currentSurveyId,
                slice_type: type,
                value: value,
                colormap: 'seismic',
                well_name: ov.showTops || ov.logCurveName ? ov.wellName : undefined,
                show_formation_tops: ov.showTops,
                log_curve_name: ov.logCurveName || undefined,
              };
            })()),
            signal: abortController.signal
          });

          if (!response.ok) {
            throw new Error(`HTTP error: ${response.status}`);
          }

          const data = await response.json();

          if (!data.success) {
            console.error('Slice extraction failed:', data.error);
            setIsLoadingSlice(false);
            resolve();
            return;
          }

      console.log('Slice extracted:', data.cached ? 'from cache' : 'fresh', data.metadata);

      // Update the survey bounds with current value
      if (surveyBounds) {
        setSurveyBounds({
          ...surveyBounds,
          [type]: {
            ...surveyBounds[type],
            current: value
          }
        });
      }

      // Create new slice data
      // Use actual survey bounds to center slices correctly on axes
      let position: [number, number, number] = [0, 0, 0];
      let rotation: [number, number, number] = [0, 0, 0];
      let dimensions: [number, number] = [500, 500];

      // Scale time/depth axis to be proportional to inline/crossline
      // This makes vertical slices look natural instead of extremely tall/thin
      const TIME_SCALE = 0.1; // Same as in slice creation from chat messages

      // Calculate world dimensions from survey bounds
      if (surveyBounds) {
        const inlineSpan = surveyBounds.inline.max - surveyBounds.inline.min;
        const crosslineSpan = surveyBounds.crossline.max - surveyBounds.crossline.min;
        const timeSpan = (surveyBounds.time.max - surveyBounds.time.min) * TIME_SCALE; // Scale time

        if (type === 'inline') {
          dimensions = [crosslineSpan, timeSpan];
        } else if (type === 'crossline') {
          dimensions = [inlineSpan, timeSpan];
        } else if (type === 'time') {
          dimensions = [inlineSpan, crosslineSpan]; // No time involved
        }
      } else {
        console.warn(`[Interactive Slice] No surveyBounds available for ${type} slice - using default dimensions`);
        dimensions = [500, 500];
      }

      // Calculate center points and positions
      if (surveyBounds) {
        const inlineCenter = (surveyBounds.inline.min + surveyBounds.inline.max) / 2;
        const crosslineCenter = (surveyBounds.crossline.min + surveyBounds.crossline.max) / 2;
        const timeCenter = (surveyBounds.time.min + surveyBounds.time.max) / 2;

        if (type === 'inline') {
          position = [value - inlineCenter, 0, 0];
          rotation = [0, Math.PI / 2, 0];
        } else if (type === 'crossline') {
          position = [0, 0, value - crosslineCenter];
          rotation = [0, 0, 0];
        } else if (type === 'time') {
          // Apply TIME_SCALE to position for consistency with dimensions
          position = [0, -(value - timeCenter) * TIME_SCALE, 0];
          rotation = [-Math.PI / 2, 0, 0];
        }
      } else {
        // Fallback if no survey bounds
        if (type === 'inline') {
          position = [value, 0, 0];
          rotation = [0, Math.PI / 2, 0];
        } else if (type === 'crossline') {
          position = [0, 0, value];
          rotation = [0, 0, 0];
        } else if (type === 'time') {
          position = [0, -value * TIME_SCALE, 0];
          rotation = [-Math.PI / 2, 0, 0];
        }
      }

      const newSlice: SliceData = {
        id: `interactive-${type}-${value}-${Date.now()}`, // Add timestamp to force re-render
        imageUrl: `data:${data.media_type};base64,${data.image}`,
        position,
        rotation,
        dimensions,
        sliceType: type,
        sliceValue: value
      };

      // Creating new interactive slice (silent)

      // Replace ALL slices of this specific type (both chat and interactive)
      // This ensures only one slice of each type exists at a time
      // Also update dimensions of other slices if surveyBounds is available (fixes stale dimensions)
      setActiveSlices(prev => {
        // Updating slices (silent)
        
        // Remove ALL slices of this type - be aggressive to prevent duplicates
        const filtered = prev.filter(s => {
          // Remove if explicit type matches (regardless of whether it's chat or interactive)
          if (s.sliceType === type) {
            // Removing slice (silent)
            return false;
          }
          
          // Keep slices of different types
          if (s.sliceType && s.sliceType !== type) {
            return true;
          }
          
          // If no explicit type, try to infer from rotation/position to be safe
          // But log warning - this shouldn't happen if metadata parsing worked
          // Keeping slice without type (silent)
          return true;
        });
        
        // Update dimensions of remaining slices if surveyBounds is available
        // This fixes stale dimensions (e.g., time slice created before surveyBounds was available)
        const updatedFiltered = filtered.map(slice => {
          if (!surveyBounds || !slice.sliceType) return slice;
          
          // Recalculate dimensions from surveyBounds to ensure they're correct
          let newDimensions: [number, number] = slice.dimensions;
          if (slice.sliceType === 'inline') {
            const crosslineSpan = surveyBounds.crossline.max - surveyBounds.crossline.min;
            const timeSpan = surveyBounds.time.max - surveyBounds.time.min;
            newDimensions = [crosslineSpan, timeSpan];
          } else if (slice.sliceType === 'crossline') {
            const inlineSpan = surveyBounds.inline.max - surveyBounds.inline.min;
            const timeSpan = surveyBounds.time.max - surveyBounds.time.min;
            newDimensions = [inlineSpan, timeSpan];
          } else if (slice.sliceType === 'time') {
            const inlineSpan = surveyBounds.inline.max - surveyBounds.inline.min;
            const crosslineSpan = surveyBounds.crossline.max - surveyBounds.crossline.min;
            newDimensions = [inlineSpan, crosslineSpan];
          }
          
          // Only update if dimensions changed (avoid unnecessary re-renders)
          if (newDimensions[0] !== slice.dimensions[0] || newDimensions[1] !== slice.dimensions[1]) {
            // Updating slice dimensions (silent)
            return { ...slice, dimensions: newDimensions };
          }
          
          return slice;
        });
        
        const result = [...updatedFiltered, newSlice];
        
        // Verify we only have one slice of this type
        const slicesOfThisType = result.filter(s => s.sliceType === type);
        if (slicesOfThisType.length > 1) {
          console.error(`[Slice Update] ERROR: Found ${slicesOfThisType.length} ${type} slices after update!`, slicesOfThisType.map(s => s.id));
          // Force deduplication - keep only the newest one
          const newestSlice = slicesOfThisType[slicesOfThisType.length - 1];
          const deduplicatedResult = result.filter(s => s.sliceType !== type || s.id === newestSlice.id);
          // Forced deduplication (silent)
          activeSlicesRef.current = deduplicatedResult;
          return deduplicatedResult;
        }
        
        // CRITICAL: Update ref IMMEDIATELY and SYNCHRONOUSLY before React state update
        // This ensures useEffect sees the latest state when it runs
        activeSlicesRef.current = result;
        
        return result;
      });

        // Clear abort controller after successful completion
        if (sliceExtractionAbortController.current === abortController) {
          sliceExtractionAbortController.current = null;
        }
        setIsLoadingSlice(false);
        setActiveSliceType(null);
        resolve();

        } catch (error: any) {
          // Ignore abort errors (request was cancelled)
          if (error.name === 'AbortError') {
            console.log('Slice extraction cancelled');
            resolve();
            return;
          }
          console.error('Slice extraction error:', error);
          setIsLoadingSlice(false);
          setActiveSliceType(null);
          resolve();
        }
      }, 300); // 300ms debounce delay
    });
  }, [currentSurveyId, surveyBounds, wellOverlay]);

  // Sync surveyBounds current values with actual displayed slices
  useEffect(() => {
    if (activeSlices.length > 0 && surveyBounds) {
      const sliceValues = extractSliceValues(activeSlices);
      let needsUpdate = false;
      
      const updatedBounds: SurveyBounds = { ...surveyBounds };
      
      if (sliceValues.inline !== undefined && surveyBounds.inline.current !== sliceValues.inline) {
        updatedBounds.inline = { ...surveyBounds.inline, current: sliceValues.inline };
        needsUpdate = true;
        // Syncing inline slider (silent)
      }
      
      if (sliceValues.crossline !== undefined && surveyBounds.crossline.current !== sliceValues.crossline) {
        updatedBounds.crossline = { ...surveyBounds.crossline, current: sliceValues.crossline };
        needsUpdate = true;
        // Syncing crossline slider (silent)
      }
      
      if (sliceValues.time !== undefined && surveyBounds.time.current !== sliceValues.time) {
        updatedBounds.time = { ...surveyBounds.time, current: sliceValues.time };
        needsUpdate = true;
        // Syncing time slider (silent)
      }
      
      if (needsUpdate) {
        // Updating survey bounds (silent)
        setSurveyBounds(updatedBounds);
      }
    }
  }, [activeSlices, surveyBounds, extractSliceValues]);

  // Auto-scroll logic
  useEffect(() => {
    if (messages.length === 0) return;

    const lastMessage = messages[messages.length - 1];

    // Only scroll if we haven't scrolled for this message yet
    if (lastMessage.id !== lastScrolledMessageId.current) {
      // Auto-scroll trigger (silent)
      lastScrolledMessageId.current = lastMessage.id;

      // Use setTimeout to ensure DOM is fully updated
      setTimeout(() => {
        if (!scrollContainerRef.current) {
          console.warn('Scroll container ref is null!');
          return;
        }

        if (lastMessage.role === 'user') {
          // Scrolling to bottom (silent)
          scrollContainerRef.current.scrollTo({
            top: scrollContainerRef.current.scrollHeight,
            behavior: 'smooth'
          });
        } else {
          // Assistant message
          const messageElement = document.getElementById(`msg-${lastMessage.id}`);
          if (messageElement) {
            // Scrolling to top (silent)

            // Calculate target scroll position
            // We want the message top to be at the top of the container (plus padding)
            const containerRect = scrollContainerRef.current.getBoundingClientRect();
            const messageRect = messageElement.getBoundingClientRect();

            // Relative position from viewport top
            // We want: newScrollTop = currentScrollTop + (messageTop - containerTop)
            // But we need to use the CURRENT scrollTop from the ref
            const currentScrollTop = scrollContainerRef.current.scrollTop;
            const relativeTop = messageRect.top - containerRect.top;

            // Target: scroll so that messageRect.top becomes containerRect.top + 20
            const targetScrollTop = currentScrollTop + relativeTop - 24;

            scrollContainerRef.current.scrollTo({
              top: targetScrollTop,
              behavior: 'smooth'
            });
          } else {
            // Message element not found - skipping scroll (silent)
          }
        }
      }, 100);
    }
  }, [messages]);

  // Timer effect for elapsed time
  useEffect(() => {
    let interval: any | null = null;

    if (isLoading && responseStartTime) {
      interval = setInterval(() => {
        setElapsedTime(Date.now() - responseStartTime);
      }, 100); // Update every 100ms
    }

    return () => {
      if (interval) clearInterval(interval);
    };
  }, [isLoading, responseStartTime]);

  // Abort any in-flight chat stream when the page unmounts (navigation away),
  // so the backend stops the Anthropic/tool loop instead of running unread.
  useEffect(() => {
    return () => {
      chatAbortController.current?.abort();
    };
  }, []);

  // Poll LLM status every 10 seconds
  useEffect(() => {
    const checkLlm = async () => {
      try {
        const resp = await fetch(`${API_BASE}/api/chat/health`);
        const data = await resp.json();
        setLlmStatus(data.llm_status || (data.status === 'healthy' ? 'green' : 'red'));
      } catch {
        setLlmStatus('red');
      }
    };
    checkLlm();
    const interval = setInterval(checkLlm, 10000);
    return () => clearInterval(interval);
  }, []);

  const handleSend = async () => {
    if (!input.trim() || isLoading) return;

    const userMessage: Message = {
      id: Date.now().toString(),
      role: 'user',
      content: [{ type: 'text', text: input }],
      timestamp: new Date(),
    };

    // Abort any in-flight chat stream before starting a new one, then create
    // a fresh controller so this request can be cancelled on send/unmount.
    chatAbortController.current?.abort();
    const abortController = new AbortController();
    chatAbortController.current = abortController;

    setMessages((prev) => [...prev, userMessage]);
    setInput('');
    setIsLoading(true);
    setCurrentResponse('');
    setToolCalls([]);
    setCurrentThinking('');
    setLiveLineageData(null);
    setIsThinking(false);
    setThinkingPhase('initial');
    setAllThinking([]);

    // Start timer
    const startTime = Date.now();
    setResponseStartTime(startTime);
    setElapsedTime(0);

    try {
      // Convert messages to API format
      const apiMessages: ChatMessage[] = messages.concat(userMessage).map((msg) => {
        // For user messages, send simple text (filter out tool_result blocks)
        if (msg.role === 'user') {
          const textContent = msg.content.find((c) => c.type === 'text') as TextContent;
          return {
            role: msg.role,
            content: textContent ? textContent.text : '',
          };
        }
        // For assistant messages, only send text blocks (exclude tool_use/tool_result)
        // Tool execution happens on the backend, we just show results in UI
        const textBlocks = msg.content.filter(c => c.type === 'text');
        if (textBlocks.length > 0) {
          // Join all text blocks
          const combinedText = textBlocks.map(b => (b as TextContent).text).join('\n\n');
          return {
            role: msg.role,
            content: combinedText,
          };
        }
        // If no text blocks, return empty (shouldn't happen)
        return {
          role: msg.role,
          content: '',
        };
      });

      let currentText = '';
      let assistantMessageId = '';

      await sendMessage(apiMessages, (event) => {
        // Received event (silent)
        // Update conversationId from done event if auto-created
        if (event.event === 'done' && event.data?.conversation_id && !activeConversationId) {
          setActiveConversationId(event.data.conversation_id);
        }

        // Parse nested claude_event if present
        if (event.event === 'claude_event' && event.data) {
          const claudeEvent = typeof event.data === 'string' ? JSON.parse(event.data) : event.data;
          // Claude event (silent)

          if (claudeEvent.type === 'message_start') {
            assistantMessageId = claudeEvent.message?.id || Date.now().toString();
            // Message started (silent)
          } else if (claudeEvent.type === 'content_block_delta' && claudeEvent.delta_type === 'text') {
            // Accumulate text silently (don't display incrementally)
            currentText += claudeEvent.text;
          } else if (claudeEvent.type === 'message_stop') {
            const messageContent = claudeEvent.message?.content || [];
            
            // DEBUG: Log message content to see if images are present
            console.log('[DEBUG] message_stop - messageContent:', {
              length: messageContent.length,
              types: messageContent.map((b: any) => b.type),
              hasImages: messageContent.some((b: any) => b.type === 'image'),
              imageBlocks: messageContent.filter((b: any) => b.type === 'image').map((b: any) => ({
                type: b.type,
                hasSource: !!b.source,
                mediaType: b.source?.media_type,
                dataLength: b.source?.data?.length
              }))
            });
            
            // Calculate elapsed time
            const endTime = Date.now();
            const timeTaken = startTime ? (endTime - startTime) / 1000 : 0;

            // Create final message with time taken
            const assistantMessage: Message = {
              id: assistantMessageId || Date.now().toString(),
              role: 'assistant',
              content: messageContent,
              timestamp: new Date(),
              model: claudeEvent.message?.model,
              usage: {
                ...claudeEvent.message?.usage,
                time_taken: timeTaken,
              },
            };

            console.log('[DEBUG] Setting message with content:', {
              messageId: assistantMessage.id,
              contentLength: assistantMessage.content.length,
              contentTypes: Array.isArray(assistantMessage.content) ? assistantMessage.content.map((b: any) => b.type) : 'not array'
            });

            setMessages((prev) => [...prev, assistantMessage]);
            setCurrentResponse('');

            // Lineage panel is manual-only — user opens via toolbar button
          }
        }

        // Handle tool execution events
        if (event.event === 'tool_call' && event.data) {
          const toolData = typeof event.data === 'string' ? JSON.parse(event.data) : event.data;
          setToolCalls((prev) => [...prev, { ...toolData, status: 'executing', startTime: Date.now() }]);
          // Detect well overlay from extract_inline_image tool calls
          if (toolData.name === 'extract_inline_image' && toolData.input?.well_name) {
            const detectedWell = toolData.input.well_name;
            const detectedCurve = toolData.input.log_curve_name || null;
            setWellOverlay((prev) => ({
              wellName: detectedWell,
              showTops: true,
              logCurveName: detectedCurve,
              availableCurves: prev.wellName === detectedWell ? prev.availableCurves : [],
            }));
            console.log('Well overlay detected from tool_call:', detectedWell, detectedCurve);
            // Fetch available curves for this well
            // Common petrophysical curve mnemonics worth displaying
            const KNOWN_CURVES = new Set([
              'GR', 'SP', 'CALI', 'BS', 'RHOB', 'DRHO', 'NPHI', 'DT', 'DTS',
              'ILD', 'ILM', 'LLD', 'LLS', 'MSFL', 'RT', 'RXO', 'PEF',
              'PHIE', 'SW', 'VSH', 'PERM', 'AIT', 'AT10', 'AT60', 'AT90',
            ]);
            fetch(`${API_BASE}/api/tools/osdu/get-well-logs`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ well_name: detectedWell }),
            })
              .then((r) => r.json())
              .then((data) => {
                if (data.available_curves) {
                  // Filter to known petrophysical curves only
                  const displayCurves = data.available_curves.filter(
                    (c: string) => KNOWN_CURVES.has(c.toUpperCase())
                  );
                  setWellOverlay((prev) =>
                    prev.wellName === detectedWell
                      ? { ...prev, availableCurves: displayCurves }
                      : prev
                  );
                  console.log('Available curves for', detectedWell, ':', displayCurves);
                }
              })
              .catch((err) => console.warn('Failed to fetch available curves:', err));
          }
        } else if (event.event === 'tool_result' && event.data) {
          const resultData = typeof event.data === 'string' ? JSON.parse(event.data) : event.data;
          setToolCalls((prev) =>
            prev.map((tc) => (tc.id === resultData.id ? { 
              ...tc, 
              status: 'completed',
              preview: resultData.preview,
              duration: tc.startTime ? Date.now() - tc.startTime : undefined
            } : tc))
          );
        } else if (event.event === 'tool_error' && event.data) {
          const errorData = typeof event.data === 'string' ? JSON.parse(event.data) : event.data;
          setToolCalls((prev) =>
            prev.map((tc) => (tc.id === errorData.id ? { ...tc, status: 'error' } : tc))
          );
        } else if (event.event === 'tool_execution_complete') {
          // Tools finished, Claude will now analyze results
          setThinkingPhase('analyzing_results');
        } else if (event.event === 'thinking_start') {
          setIsThinking(true);
          // If we already have thinking content, we're in a new phase (analyzing results)
          if (currentThinking) {
            setAllThinking(prev => [...prev, currentThinking]);
            setThinkingPhase('analyzing_results');
          }
          setCurrentThinking('');
        } else if (event.event === 'thinking_delta' && event.data) {
          const thinkingData = typeof event.data === 'string' ? JSON.parse(event.data) : event.data;
          setCurrentThinking((prev) => prev + (thinkingData.text || ''));
        } else if (event.event === 'thinking_stop') {
          setIsThinking(false);
        } else if (event.event === 'lineage_update' && event.data) {
          const update = typeof event.data === 'string' ? JSON.parse(event.data) : event.data;
          setLiveLineageData((prev) => {
            const existingNodes = prev?.nodes || [];
            const existingEdges = prev?.edges || [];
            const newNode: LineageNode = update.node;
            // Build edges from parent_ids
            const newEdges = (newNode.parent_ids || []).map((pid: string) => ({
              parent_id: pid,
              child_id: newNode.id,
            }));
            return {
              session_id: prev?.session_id || activeConversationId || 'default',
              nodes: [...existingNodes, newNode],
              edges: [...existingEdges, ...newEdges],
              summary: update.summary || prev?.summary || { node_count: existingNodes.length + 1 },
            };
          });
        } else if (event.event === 'lineage_complete' && event.data) {
          const completeData = typeof event.data === 'string' ? JSON.parse(event.data) : event.data;
          setLiveLineageData(completeData);
        } else if (event.event === 'validation_detail' && event.data) {
          // Attach per-message validator output to the latest assistant message
          // at the time the event arrives. Tiny follow-up messages that come
          // after will not have .validation set, so they won't render a panel.
          const detail = typeof event.data === 'string' ? JSON.parse(event.data) : event.data;
          setMessages((prev) => {
            for (let i = prev.length - 1; i >= 0; i--) {
              if (prev[i].role === 'assistant') {
                const updated = [...prev];
                updated[i] = { ...updated[i], validation: detail };
                return updated;
              }
            }
            return prev;
          });
        } else if (event.event === 'done') {
          // Done event (silent)
          setIsLoading(false);
        }
      }, { conversationId: activeConversationId || undefined, signal: abortController.signal });

      // sendMessage completed (silent)
    } catch (error) {
      // A deliberate abort (new send or unmount) is not an error — drop it
      // silently instead of rendering an error bubble.
      if (error instanceof Error && error.name === 'AbortError') {
        return;
      }
      console.error('Error sending message:', error);
      const errorMessage: Message = {
        id: Date.now().toString(),
        role: 'assistant',
        content: [{ type: 'text', text: `Error: ${error instanceof Error ? error.message : 'Unknown error'}` }],
        timestamp: new Date(),
      };
      setMessages((prev) => [...prev, errorMessage]);
    } finally {
      // Clear the controller if it still points at this request.
      if (chatAbortController.current === abortController) {
        chatAbortController.current = null;
      }
      setIsLoading(false);
      setCurrentResponse('');
      setToolCalls([]);
      setCurrentThinking('');
      setIsThinking(false);
      setThinkingPhase('initial');
      setAllThinking([]);
      setResponseStartTime(null);
      setElapsedTime(0);
    }
  };

  const handleKeyPress = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const renderContent = (content: ContentBlock[]) => {
    return content.map((block, index) => {
      if (block.type === 'text') {
        const textBlock = block as TextContent;

        // Check if this is a metadata block (JSON with slice info) - hide it from chat view
        // These are used for 3D visualization, not meant to be displayed as text
        const text = textBlock.text;
        if (text.trim().startsWith('{')) {
          // Hide slice metadata (has inline_number, crossline_number, or time_value)
          if (text.includes('"inline_number"') || text.includes('"crossline_number"') || text.includes('"time_value"')) {
            return null;
          }
          // Hide survey info metadata if it's adjacent to an image
          if (index > 0 && content[index - 1].type === 'image') {
            if (text.includes('"survey_id"')) {
              return null;
            }
          }
        }

        // Check if text contains validation report section
        const validationMarker = '## Validation Report';
        const hasValidationReport = textBlock.text.includes(validationMarker);

        if (hasValidationReport) {
          // Split the text into main content and validation report
          const parts = textBlock.text.split(validationMarker);
          const mainContent = parts[0];
          const validationContent = validationMarker + (parts[1] || '');

          // Extract verdict from validation content
          let verdict: 'APPROVED' | 'WARNING' | 'REJECTED' = 'APPROVED';
          if (validationContent.includes('❌ **REJECTED**') || validationContent.includes('REJECTED')) {
            verdict = 'REJECTED';
          } else if (validationContent.includes('⚠️ **WARNING**') || validationContent.includes('WARNING')) {
            verdict = 'WARNING';
          }

          return (
            <div key={index}>
              {/* Render main content as regular markdown */}
              {mainContent && (
                <div className="prose prose-sm" style={{ maxWidth: 'none', marginLeft: 0, marginRight: 0 }}>
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>
                    {mainContent}
                  </ReactMarkdown>
                </div>
              )}

              {/* Render validation report as collapsible */}
              <CollapsibleValidationReport
                content={validationContent}
                verdict={verdict}
              />
            </div>
          );
        }

        // Regular markdown rendering for non-validation text
        // Filter out image references that might be in the text (they're handled separately)
        return (
          <div key={index} className="prose prose-sm" style={{ maxWidth: 'none', marginLeft: 0, marginRight: 0 }}>
            <ReactMarkdown 
              remarkPlugins={[remarkGfm]}
              components={{
                // Override image rendering to prevent broken image URLs
                img: ({ src, alt }) => {
                  // If src looks like a tool name or invalid URL, don't render it
                  if (!src || src.startsWith('http') || src.startsWith('data:') || src.startsWith('/')) {
                    return <img src={src} alt={alt} />;
                  }
                  // Skip invalid image references
                  // Skipping invalid image reference (silent)
                  return null;
                }
              }}
            >
              {textBlock.text}
            </ReactMarkdown>
          </div>
        );
      } else if (block.type === 'image') {
        const imageBlock = block as ImageContent;
        return (
          <CollapsibleImage
            key={index}
            src={`data:${imageBlock.source.media_type};base64,${imageBlock.source.data}`}
            alt="Seismic visualization"
            title="Seismic Data Visualization"
          />
        );
      } else if (block.type === 'tool_use') {
        const toolBlock = block as ToolUseContent;
        return (
          <CollapsibleToolCall
            key={index}
            name={toolBlock.name}
            input={toolBlock.input}
            status="completed"
          />
        );
      } else if (block.type === 'thinking') {
        // Render thinking block from historical messages
        const thinkingBlock = block as any;
        return (
          <ThinkingPanel
            key={index}
            thinking={thinkingBlock.thinking || ''}
            isActive={false}
          />
        );
      } else if (block.type === 'tool_result') {
        const resultBlock = block as ToolResultContent;

        // Check if content is an array of content blocks (could include images)
        if (Array.isArray(resultBlock.content)) {
          return (
            <div key={index} style={{ margin: '8px 0' }}>
              {resultBlock.content.map((item: any, i: number) => {
                if (item.type === 'image') {
                  return (
                    <CollapsibleImage
                      key={i}
                      src={`data:${item.source?.media_type || 'image/jpeg'};base64,${item.source?.data}`}
                      alt="Tool result image"
                      title="Tool Result - Seismic Data"
                    />
                  );
                } else if (item.type === 'text') {
                  return (
                    <div key={i} style={{
                      backgroundColor: '#3a4149',
                      border: '1px solid rgba(206, 223, 231, 0.3)',
                      borderRadius: '8px',
                      padding: '12px',
                      margin: '8px 0'
                    }}>
                      <div style={{ fontSize: '14px', fontWeight: 500, color: '#cedfe7' }}>✓ Tool result</div>
                      <pre style={{
                        fontSize: '11px',
                        color: '#9ca3af',
                        marginTop: '4px',
                        overflowX: 'auto',
                        maxHeight: '160px',
                        whiteSpace: 'pre-wrap',
                        wordBreak: 'break-word'
                      }}>
                        {item.text?.slice(0, 500)}
                        {item.text && item.text.length > 500 && '...'}
                      </pre>
                    </div>
                  );
                } else {
                  return (
                    <div key={i} style={{
                      backgroundColor: '#3a4149',
                      border: '1px solid rgba(206, 223, 231, 0.3)',
                      borderRadius: '8px',
                      padding: '12px',
                      margin: '8px 0'
                    }}>
                      <div style={{ fontSize: '14px', fontWeight: 500, color: '#cedfe7' }}>✓ Tool result</div>
                      <pre style={{
                        fontSize: '11px',
                        color: '#9ca3af',
                        marginTop: '4px',
                        overflowX: 'auto',
                        maxHeight: '160px',
                        whiteSpace: 'pre-wrap',
                        wordBreak: 'break-word'
                      }}>
                        {JSON.stringify(item, null, 2).slice(0, 500)}
                      </pre>
                    </div>
                  );
                }
              })}
            </div>
          );
        }

        // Original string/simple content handling
        return (
          <div key={index} style={{
            backgroundColor: '#3a4149',
            border: '1px solid rgba(206, 223, 231, 0.3)',
            borderRadius: '8px',
            padding: '12px',
            margin: '8px 0'
          }}>
            <div style={{ fontSize: '14px', fontWeight: 500, color: '#cedfe7' }}>✓ Tool result</div>
            <pre style={{
              fontSize: '11px',
              color: '#9ca3af',
              marginTop: '4px',
              overflowX: 'auto',
              maxHeight: '160px',
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-word'
            }}>
              {typeof resultBlock.content === 'string'
                ? resultBlock.content.slice(0, 500)
                : JSON.stringify(resultBlock.content, null, 2).slice(0, 500)}
              {(typeof resultBlock.content === 'string' ? resultBlock.content.length : JSON.stringify(resultBlock.content).length) > 500 && '...'}
            </pre>
          </div>
        );
      }
      return null;
    });
  };

  return (
    <>
      <style>{`
        @keyframes bounce {
          0%, 100% { transform: translateY(0); }
          50% { transform: translateY(-4px); }
        }
        @keyframes spin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
        @keyframes wave {
          0%, 100% { transform: translateY(0); }
          25% { transform: translateY(-3px); }
          50% { transform: translateY(0); }
          75% { transform: translateY(3px); }
        }
        .processing-dot {
          display: inline-block;
          animation: wave 1.2s ease-in-out infinite;
        }
        .processing-dot:nth-child(1) { animation-delay: 0s; }
        .processing-dot:nth-child(2) { animation-delay: 0.2s; }
        .processing-dot:nth-child(3) { animation-delay: 0.4s; }
      `}</style>
      <div style={{
        display: 'flex',
        flexDirection: 'column',
        width: '100%',
        height: '100vh',
        backgroundColor: '#2c323a',
        overflow: 'hidden'
      }}>
        {/* Header - Bluware Dark Theme */}
        <header
          style={{
            height: '88px',
            backgroundColor: '#2c323a',
            borderBottom: '1px solid rgba(255, 255, 255, 0.1)',
            padding: '0 32px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexShrink: 0
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
            {/* Sidebar toggle */}
            <button
              onClick={() => setIsSidebarOpen(!isSidebarOpen)}
              style={{
                padding: '6px 8px',
                background: 'none',
                border: '1px solid rgba(255, 255, 255, 0.15)',
                borderRadius: '6px',
                color: '#9ca3af',
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                fontSize: '18px',
                transition: 'all 0.2s',
              }}
              onMouseEnter={(e) => { e.currentTarget.style.color = '#cedfe7'; e.currentTarget.style.borderColor = '#cedfe7'; }}
              onMouseLeave={(e) => { e.currentTarget.style.color = '#9ca3af'; e.currentTarget.style.borderColor = 'rgba(255, 255, 255, 0.15)'; }}
              title={isSidebarOpen ? 'Hide sidebar' : 'Show sidebar'}
            >
              {isSidebarOpen ? '\u2630' : '\u2630'}
            </button>
            <img
              src="/geoagent-logo.png"
              alt="Bluware GeoAgent"
              className="object-contain"
              style={{
                height: '64px',
                filter: 'brightness(1.4) saturate(1.3) drop-shadow(0 0 8px rgba(150,210,220,0.4))'
              }}
            />
            <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <h1 style={{ color: '#cedfe7', fontSize: '24px', fontWeight: 'bold', margin: 0 }}>Bluware GeoAgent</h1>
                <span
                  title={llmStatus === 'green' ? 'Claude API operational' : llmStatus === 'amber' ? 'Claude API error (billing/rate limit)' : llmStatus === 'red' ? 'Claude API unreachable' : 'Checking...'}
                  style={{
                    width: '10px',
                    height: '10px',
                    borderRadius: '50%',
                    backgroundColor: llmStatus === 'green' ? '#22c55e' : llmStatus === 'amber' ? '#f59e0b' : llmStatus === 'red' ? '#ef4444' : '#6b7280',
                    boxShadow: llmStatus === 'green' ? '0 0 6px #22c55e' : llmStatus === 'amber' ? '0 0 6px #f59e0b' : llmStatus === 'red' ? '0 0 6px #ef4444' : 'none',
                    display: 'inline-block',
                    flexShrink: 0,
                  }}
                />
              </div>
              <p style={{ color: '#9ca3af', fontSize: '13px', margin: 0 }}>Verifiable Agentic AI for Subsurface</p>
            </div>
          </div>

          {/* Right Side: Profile Selector + ScaleOut Config + Status Button */}
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            {/* Data Source Mode Selector */}
            <div style={{ position: 'relative' }}>
              <button
                onClick={() => setShowModeDropdown(!showModeDropdown)}
                aria-label="Data source mode"
                title="Data source mode — single vs mixed"
                style={{
                  display: 'flex', alignItems: 'center', gap: '6px',
                  padding: '6px 12px', borderRadius: '6px',
                  border: '1px solid rgba(255,255,255,0.2)',
                  backgroundColor: dataSourceMode === 'osdu' ? '#1976d2' : dataSourceMode === 'local' ? '#2e7d32' : '#ed6c02',
                  color: '#fff', fontSize: '13px', fontWeight: 500, cursor: 'pointer',
                }}
              >
                {dataSourceMode === 'osdu' ? <Database size={14} /> : dataSourceMode === 'local' ? <HardDrive size={14} /> : <Layers size={14} />}
                {dataSourceMode.toUpperCase()}
              </button>
              {showModeDropdown && (
                <div style={{
                  position: 'absolute', top: '100%', right: 0, marginTop: '4px', zIndex: 1000,
                  backgroundColor: '#2c323a', border: '1px solid rgba(255,255,255,0.2)', borderRadius: '8px',
                  padding: '4px', minWidth: '160px',
                }}>
                  {(['osdu', 'local', 'mixed'] as const).map(mode => (
                    <button
                      key={mode}
                      onClick={() => {
                        if (mode !== dataSourceMode) {
                          if (messages.length > 0 && !confirm('Changing data source will start a new conversation. Continue?')) return;
                          setDataSourceMode(mode);
                          localStorage.setItem('geoagent_data_source_mode', mode);
                          fetch(`${API_BASE}/api/chat/data-source-mode`, {
                            method: 'PUT', headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ mode }),
                          });
                          setMessages([]);
                        }
                        setShowModeDropdown(false);
                      }}
                      style={{
                        display: 'flex', alignItems: 'center', gap: '8px', width: '100%',
                        padding: '8px 12px', border: 'none', borderRadius: '6px',
                        backgroundColor: mode === dataSourceMode ? 'rgba(25,118,210,0.2)' : 'transparent',
                        color: '#cedfe7', fontSize: '13px', cursor: 'pointer', textAlign: 'left',
                      }}
                    >
                      {mode === 'osdu' ? (
                        <img
                          src="/edi-logo.png"
                          alt="AWS EDI"
                          title="AWS Energy Data Insights"
                          style={{ height: '20px', verticalAlign: 'middle' }}
                        />
                      ) : mode === 'local' ? (
                        <><HardDrive size={14} /> Local</>
                      ) : (
                        <><Layers size={14} /> Mixed</>
                      )}
                      {mode === dataSourceMode && ' ✓'}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <VDSProfileSelector
              onProfileChange={(profile) => {
                console.log('Switched to VDS profile:', profile.name);
              }}
            />

            {/* Right Panel Toggles - Map and 3D View */}
            <div style={{ 
              display: 'flex', 
              alignItems: 'center', 
              gap: '4px',
              backgroundColor: '#3a4149',
              borderRadius: '8px',
              padding: '4px',
              border: '1px solid rgba(255, 255, 255, 0.2)'
            }}>
              {/* Map Toggle */}
              <button
                onClick={() => {
                  if (rightPanelView === 'map') {
                    setRightPanelView('none');
                    setIsMapPanelOpen(false);
                  } else {
                    setRightPanelView('map');
                    setIsMapPanelOpen(true);
                    setIsVizPanelOpen(false);
                    setIsScaleOutPanelOpen(false);
                  }
                }}
                style={{
                  padding: '6px 12px',
                  backgroundColor: rightPanelView === 'map' ? '#1976d2' : 'transparent',
                  border: 'none',
                  borderRadius: '6px',
                  color: rightPanelView === 'map' ? '#fff' : '#9ca3af',
                  fontSize: '13px',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                  transition: 'all 0.2s'
                }}
                title="Survey Map - View global seismic data distribution"
              >
                <Map size={16} />
                Map
              </button>

              {/* 3D View Toggle */}
              <button
                onClick={() => {
                  if (rightPanelView === '3d') {
                    setRightPanelView('none');
                    setIsVizPanelOpen(false);
                  } else {
                    setRightPanelView('3d');
                    setIsVizPanelOpen(true);
                    setIsMapPanelOpen(false);
                    setIsScaleOutPanelOpen(false);
                  }
                }}
                style={{
                  padding: '6px 12px',
                  backgroundColor: rightPanelView === '3d' ? '#1976d2' : 'transparent',
                  border: 'none',
                  borderRadius: '6px',
                  color: rightPanelView === '3d' ? '#fff' : '#9ca3af',
                  fontSize: '13px',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                  transition: 'all 0.2s'
                }}
                title="3D Visualization - View extracted slices in 3D"
              >
                <Box size={16} />
                3D {activeSlices.length > 0 && `(${activeSlices.length})`}
              </button>

              {/* ScaleOut Toggle */}
              <button
                onClick={() => {
                  if (rightPanelView === 'scaleout') {
                    setRightPanelView('none');
                    setIsScaleOutPanelOpen(false);
                  } else {
                    setRightPanelView('scaleout');
                    setIsScaleOutPanelOpen(true);
                    setIsVizPanelOpen(false);
                    setIsMapPanelOpen(false);
                  }
                }}
                style={{
                  padding: '6px 12px',
                  backgroundColor: rightPanelView === 'scaleout' ? '#1976d2' : 'transparent',
                  border: 'none',
                  borderRadius: '6px',
                  color: rightPanelView === 'scaleout' ? '#fff' : '#9ca3af',
                  fontSize: '13px',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                  transition: 'all 0.2s'
                }}
                title="ScaleOut - Seismic processing workflows"
              >
                <Zap size={16} />
                ScaleOut
              </button>

              {/* Lineage Toggle */}
              <button
                onClick={() => {
                  if (rightPanelView === 'lineage') {
                    setRightPanelView('none');
                    setIsLineagePanelOpen(false);
                  } else {
                    setRightPanelView('lineage');
                    setIsLineagePanelOpen(true);
                    setIsVizPanelOpen(false);
                    setIsMapPanelOpen(false);
                    setIsScaleOutPanelOpen(false);
                  }
                }}
                style={{
                  padding: '6px 12px',
                  backgroundColor: rightPanelView === 'lineage' ? '#1976d2' : 'transparent',
                  border: 'none',
                  borderRadius: '6px',
                  color: rightPanelView === 'lineage' ? '#fff' : '#9ca3af',
                  fontSize: '13px',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                  transition: 'all 0.2s'
                }}
                title="VERITY Lineage - View activity DAG and Evidence Support scores"
              >
                <Shield size={16} />
                VERITY <sup style={{ fontSize: '8px', opacity: 0.9, fontWeight: 600, letterSpacing: '0.8px', color: '#f59e0b' }}>PATENT PENDING</sup>
              </button>
            </div>

            {/* Export PDF Button */}
            <button
              onClick={() => setIsExportDialogOpen(true)}
              disabled={!activeConversationId}
              style={{
                padding: '8px',
                backgroundColor: '#3a4149',
                border: '1px solid rgba(255, 255, 255, 0.2)',
                borderRadius: '8px',
                color: activeConversationId ? '#cedfe7' : '#6b7280',
                cursor: activeConversationId ? 'pointer' : 'default',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                transition: 'all 0.2s',
                opacity: activeConversationId ? 1 : 0.5,
              }}
              onMouseEnter={(e) => {
                if (activeConversationId) {
                  e.currentTarget.style.backgroundColor = '#4a5259';
                  e.currentTarget.style.borderColor = '#cedfe7';
                }
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.backgroundColor = '#3a4149';
                e.currentTarget.style.borderColor = 'rgba(255, 255, 255, 0.2)';
              }}
              title="Export conversation as PDF report"
            >
              <FileDown size={20} />
            </button>

            {/* Settings Button */}
            <button
              onClick={() => setIsSettingsModalOpen(true)}
              style={{
                padding: '8px',
                backgroundColor: '#3a4149',
                border: '1px solid rgba(255, 255, 255, 0.2)',
                borderRadius: '8px',
                color: '#cedfe7',
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                transition: 'all 0.2s'
              }}
              onMouseEnter={(e) => {
                e.currentTarget.style.backgroundColor = '#4a5259';
                e.currentTarget.style.borderColor = '#cedfe7';
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.backgroundColor = '#3a4149';
                e.currentTarget.style.borderColor = 'rgba(255, 255, 255, 0.2)';
              }}
              title="Settings - Configure DataHub and ScaleOut"
            >
              <Settings size={20} />
            </button>

            {/* Status Button */}
            <button
              onClick={() => setIsStatusPanelOpen(true)}
              style={{
                padding: '8px 16px',
                backgroundColor: '#3a4149',
                border: '1px solid rgba(255, 255, 255, 0.2)',
                borderRadius: '8px',
                color: '#cedfe7',
                fontSize: '14px',
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                transition: 'all 0.2s'
              }}
              onMouseEnter={(e) => {
                e.currentTarget.style.backgroundColor = '#4a5259';
                e.currentTarget.style.borderColor = '#cedfe7';
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.backgroundColor = '#3a4149';
                e.currentTarget.style.borderColor = 'rgba(255, 255, 255, 0.2)';
              }}
            >
              <svg
                width="20"
                height="20"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M20 7h-9"></path>
                <path d="M14 17H5"></path>
                <circle cx="17" cy="17" r="3"></circle>
                <circle cx="7" cy="7" r="3"></circle>
              </svg>
              System Status
            </button>
          </div>
        </header>

        {/* Content area: sidebar + chat */}
        <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
          <ConversationSidebar
            isOpen={isSidebarOpen}
            activeConversationId={activeConversationId}
            onSelectConversation={handleSelectConversation}
            onNewConversation={handleNewConversation}
            onDeleteConversation={handleDeleteConversation}
            onDeleteAllConversations={handleDeleteAllConversations}
          />

          {/* Chat content column */}
          <div style={{ display: 'flex', flexDirection: 'column', flex: 1, overflow: 'hidden' }}>
        {/* Messages */}
        <div
          ref={scrollContainerRef}
          data-testid="chat-scroll"
          style={{
            flex: 1,
            overflowY: 'auto',
            overflowX: 'hidden',
            padding: '16px 24px',
            marginRight: (isVizPanelOpen || isMapPanelOpen || isScaleOutPanelOpen || isLineagePanelOpen) ? `${rightPanelWidth}%` : '0', // Adjust width for right panel
            transition: 'margin-right 0.3s ease'
          }}>
          <div style={{ maxWidth: '896px', margin: '0 auto' }}>
            {messages.map((message) => {
              const copyMessage = async () => {
                const textParts = (message.content || [])
                  .filter((b: any) => b.type === 'text')
                  .map((b: any) => b.text || '')
                  .join('\n\n');
                const plain = String(await remark().use(stripMarkdown).process(textParts));
                navigator.clipboard.writeText(plain);
              };
              return (
              <div
                key={message.id}
                id={`msg-${message.id}`}
                className="message-container"
                style={{
                  display: 'flex',
                  justifyContent: message.role === 'user' ? 'flex-end' : 'flex-start',
                  marginBottom: '16px',
                  position: 'relative',
                }}
                onMouseEnter={(e) => {
                  const btn = e.currentTarget.querySelector('.copy-msg-btn') as HTMLElement;
                  if (btn) btn.style.opacity = '1';
                }}
                onMouseLeave={(e) => {
                  const btn = e.currentTarget.querySelector('.copy-msg-btn') as HTMLElement;
                  if (btn) btn.style.opacity = '0';
                }}
              >
                <div
                  style={{
                    maxWidth: '768px',
                    borderRadius: '8px',
                    padding: '12px 16px',
                    position: 'relative',
                    ...(message.role === 'user'
                      ? {
                        backgroundColor: '#1976d2',
                        color: '#fff'
                      }
                      : {
                        backgroundColor: '#3a4149',
                        border: '1px solid rgba(255, 255, 255, 0.1)',
                        color: '#f4f4f4'
                      })
                  }}
                >
                  {/* Copy button — appears on hover */}
                  <button
                    className="copy-msg-btn"
                    onClick={(e) => { e.stopPropagation(); copyMessage(); }}
                    title="Copy as plain text"
                    style={{
                      position: 'absolute', top: '6px', right: '6px',
                      padding: '4px 6px', borderRadius: '4px', border: 'none',
                      backgroundColor: 'rgba(0,0,0,0.3)', color: '#9ca3af',
                      cursor: 'pointer', fontSize: '11px', opacity: 0,
                      transition: 'opacity 0.15s',
                    }}
                  >
                    Copy
                  </button>
                  {message.role === 'assistant' && message.validation && (
                    <ValidatorFlaggedPanel validation={message.validation} />
                  )}
                  {renderContent(message.content)}
                  {message.usage && (
                    <div style={{
                      fontSize: '11px',
                      marginTop: '12px',
                      paddingTop: '8px',
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      borderTop: '1px solid rgba(255, 255, 255, 0.1)',
                      color: '#9ca3af'
                    }}>
                      <span>Tokens: {message.usage.input_tokens} in / {message.usage.output_tokens} out</span>
                      {message.usage.time_taken && (
                        <span style={{ fontWeight: 500, color: '#cedfe7' }}>
                          ⏱️ {message.usage.time_taken.toFixed(2)}s
                        </span>
                      )}
                    </div>
                  )}
                </div>
              </div>
              );
            })}

            {/* Enhanced loading indicator with tool execution details */}
            {isLoading && !currentResponse && (
              <div style={{ display: 'flex', justifyContent: 'flex-start', marginBottom: '16px' }}>
                <div style={{
                  maxWidth: '768px',
                  borderRadius: '8px',
                  padding: '16px 24px',
                  backgroundColor: '#3a4149',
                  border: '1px solid rgba(255, 255, 255, 0.1)'
                }}>
                  {/* Header with status and timer */}
                  <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: toolCalls.length > 0 ? '12px' : '0' }}>
                    <div style={{ display: 'flex', gap: '4px' }}>
                      <div style={{
                        width: '8px',
                        height: '8px',
                        borderRadius: '50%',
                        backgroundColor: '#cedfe7',
                        animation: 'bounce 1s infinite',
                        animationDelay: '0ms'
                      }}></div>
                      <div style={{
                        width: '8px',
                        height: '8px',
                        borderRadius: '50%',
                        backgroundColor: '#cedfe7',
                        animation: 'bounce 1s infinite',
                        animationDelay: '150ms'
                      }}></div>
                      <div style={{
                        width: '8px',
                        height: '8px',
                        borderRadius: '50%',
                        backgroundColor: '#cedfe7',
                        animation: 'bounce 1s infinite',
                        animationDelay: '300ms'
                      }}></div>
                    </div>
                    <span style={{ fontSize: '14px', fontWeight: 500, color: '#9ca3af' }}>
                      {isThinking
                        ? `Thinking... ${(elapsedTime / 1000).toFixed(1)}s`
                        : toolCalls.length > 0
                          ? `Executing tools... ${(elapsedTime / 1000).toFixed(1)}s`
                          : `Providing Insights ... ${(elapsedTime / 1000).toFixed(1)}s`
                      }
                    </span>
                  </div>

                  {/* Extended Thinking Panel - shows Claude's reasoning process */}
                  {(isThinking || currentThinking || allThinking.length > 0) && (
                    <ThinkingPanel 
                      thinking={currentThinking} 
                      isActive={isThinking}
                      phase={thinkingPhase}
                      previousThinking={allThinking}
                    />
                  )}

                  {/* Tool execution details - collapsible section */}
                  {toolCalls.length > 0 && (
                    <ToolsSection toolCalls={toolCalls} />
                  )}
                </div>
              </div>
            )}

            <div ref={messagesEndRef} />
          </div>
        </div>

        {/* Input */}
        <div style={{
          backgroundColor: '#2c323a',
          borderTop: '1px solid rgba(255, 255, 255, 0.1)',
          padding: '16px 28px',
          flexShrink: 0,
          marginRight: (isVizPanelOpen || isMapPanelOpen || isScaleOutPanelOpen || isLineagePanelOpen) ? `${rightPanelWidth}%` : '0', // Adjust width for panel
          transition: 'margin-right 0.3s ease'
        }}>
          <div style={{ maxWidth: '1024px', margin: '0 auto', width: '100%' }}>
            <div style={{ display: 'flex', gap: '8px' }}>
              <textarea
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyPress={handleKeyPress}
                placeholder="Ask about your subsurface data... (Press Enter to send, Shift+Enter for new line)"
                style={{
                  flex: 1,
                  borderRadius: '8px',
                  padding: '14px 18px',
                  backgroundColor: '#3a4149',
                  border: '1px solid rgba(255, 255, 255, 0.2)',
                  color: '#f4f4f4',
                  fontSize: '15px',
                  resize: 'none',
                  outline: 'none',
                  fontFamily: 'inherit',
                  lineHeight: '1.4'
                }}
                onFocus={(e) => e.currentTarget.style.borderColor = '#cedfe7'}
                onBlur={(e) => e.currentTarget.style.borderColor = 'rgba(255, 255, 255, 0.2)'}
                rows={3}
                disabled={isLoading}
              />
              <button
                onClick={handleSend}
                disabled={isLoading || !input.trim()}
                style={{
                  padding: '14px 28px',
                  backgroundColor: isLoading || !input.trim() ? '#6b7280' : '#1976d2',
                  color: '#fff',
                  borderRadius: '8px',
                  border: 'none',
                  fontWeight: 600,
                  fontSize: '15px',
                  cursor: isLoading || !input.trim() ? 'not-allowed' : 'pointer',
                  transition: 'background-color 0.2s',
                  whiteSpace: 'nowrap'
                }}
                onMouseEnter={(e) => {
                  if (!isLoading && input.trim()) {
                    e.currentTarget.style.backgroundColor = '#1565c0';
                  }
                }}
                onMouseLeave={(e) => {
                  if (!isLoading && input.trim()) {
                    e.currentTarget.style.backgroundColor = '#1976d2';
                  }
                }}
              >
                {isLoading ? (
                  <span>
                    Processing
                    <span className="processing-dot">.</span>
                    <span className="processing-dot">.</span>
                    <span className="processing-dot">.</span>
                  </span>
                ) : 'Ask'}
              </button>
            </div>
            <div style={{
              fontSize: '12px',
              marginTop: '10px',
              padding: '10px 14px',
              color: '#9ca3af',
              backgroundColor: 'rgba(255, 255, 255, 0.04)',
              borderRadius: '6px',
              borderLeft: '3px solid rgba(255, 193, 7, 0.6)',
              fontStyle: 'italic',
              textAlign: 'center',
              lineHeight: '1.5'
            }}>
              ⚠️ AI-generated results may contain inaccuracies. Please validate interpretations and findings against original data and domain expertise before making critical decisions.
            </div>
          </div>
        </div>
          </div>{/* End chat content column */}
        </div>{/* End content area: sidebar + chat */}

        {/* System Status Panel */}
        <SystemStatusPanel
          isOpen={isStatusPanelOpen}
          onClose={() => setIsStatusPanelOpen(false)}
        />

        {/* Settings Modal */}
        <SettingsModal
          isOpen={isSettingsModalOpen}
          onClose={() => setIsSettingsModalOpen(false)}
        />

        {/* Export Dialog */}
        <ExportDialog
          isOpen={isExportDialogOpen}
          onClose={() => setIsExportDialogOpen(false)}
          conversationId={activeConversationId}
          conversationTitle={activeConversationTitle}
        />

        {/* Resizable Splitter */}
        <ResizableSplitter
          isOpen={isVizPanelOpen || isMapPanelOpen || isScaleOutPanelOpen || isLineagePanelOpen}
          currentWidth={rightPanelWidth}
          minWidth={25}
          maxWidth={75}
          onWidthChange={setRightPanelWidth}
        />
        {/* 3D Visualization Panel */}
        <VisualizationPanel
          isOpen={isVizPanelOpen}
          onClose={() => {
            setIsVizPanelOpen(false);
            setRightPanelView('none');
          }}
          slices={activeSlices}
          surveyBounds={surveyBounds}
          onSliceChange={handleSliceChange}
          isLoadingSlice={isLoadingSlice}
          activeSliceType={activeSliceType}
          panelWidth={rightPanelWidth}
          wellOverlay={wellOverlay}
          onWellOverlayChange={(newOverlay) => {
            setWellOverlay(newOverlay);
            // Re-extract current slice with updated overlay — pass directly to avoid stale closure
            if (surveyBounds && currentSurveyId) {
              const type = activeSliceType || 'inline';
              const value = surveyBounds[type === 'time' ? 'time' : type]?.current;
              if (value !== undefined) {
                handleSliceChange(type, value, newOverlay);
              }
            }
          }}
        />

        {/* Survey Map Panel - Kibana Integration */}
        <MapPanel
          isOpen={isMapPanelOpen}
          onClose={() => {
            setIsMapPanelOpen(false);
            setRightPanelView('none');
          }}
          panelWidth={rightPanelWidth}
          onSurveySelect={(surveyId, surveyName) => {
            console.log('Survey selected from map:', surveyId, surveyName);
          }}
          onWellSelect={(wellName) => {
            // Pre-populate chat input with trace extraction query
            const query = currentSurveyId
              ? `Extract trace at well ${wellName} from ${currentSurveyId} with GR log`
              : `Extract trace at well ${wellName} with GR log`;
            setInput(query);
            // Close map and focus chat
            setIsMapPanelOpen(false);
            setRightPanelView('none');
          }}
        />

        {/* ScaleOut Workflow Panel */}
        <ScaleOutPanel
          isOpen={isScaleOutPanelOpen}
          onClose={() => {
            setIsScaleOutPanelOpen(false);
            setRightPanelView('none');
          }}
          panelWidth={rightPanelWidth}
        />

        {/* VERITY Lineage Panel */}
        <LineagePanel
          isOpen={isLineagePanelOpen}
          onClose={() => {
            setIsLineagePanelOpen(false);
            setRightPanelView('none');
          }}
          panelWidth={rightPanelWidth}
          conversationId={activeConversationId || "default"}
          liveData={liveLineageData}
        />
      </div>
    </>
  );
}
