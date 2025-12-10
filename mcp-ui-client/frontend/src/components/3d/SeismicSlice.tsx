import React, { useEffect, useState, useRef, memo } from 'react';
import { TextureLoader, DoubleSide, Texture } from 'three';
import * as THREE from 'three';

interface SeismicSliceProps {
  imageUrl: string;
  position: [number, number, number];
  rotation: [number, number, number];
  dimensions: [number, number]; // Final width, height in world units (from SeismicCanvas)
  opacity?: number;
  sliceType?: 'inline' | 'crossline' | 'time';
}

// Custom comparison for React.memo - compare array VALUES not references
const arePropsEqual = (prevProps: SeismicSliceProps, nextProps: SeismicSliceProps): boolean => {
  return (
    prevProps.imageUrl === nextProps.imageUrl &&
    prevProps.opacity === nextProps.opacity &&
    prevProps.sliceType === nextProps.sliceType &&
    prevProps.dimensions[0] === nextProps.dimensions[0] &&
    prevProps.dimensions[1] === nextProps.dimensions[1] &&
    prevProps.position[0] === nextProps.position[0] &&
    prevProps.position[1] === nextProps.position[1] &&
    prevProps.position[2] === nextProps.position[2] &&
    prevProps.rotation[0] === nextProps.rotation[0] &&
    prevProps.rotation[1] === nextProps.rotation[1] &&
    prevProps.rotation[2] === nextProps.rotation[2]
  );
};

/**
 * SeismicSlice - Renders a single seismic slice as a textured plane
 * 
 * Uses dimensions directly from props (calculated by SeismicCanvas as uniform 100x100).
 * The texture stretches to fit the plane, which is standard for seismic visualization.
 */
const SeismicSliceComponent: React.FC<SeismicSliceProps> = ({ 
  imageUrl, 
  position, 
  rotation, 
  dimensions,
  opacity = 1.0,
  sliceType
}) => {
  const [texture, setTexture] = useState<Texture | null>(null);
  const loaderRef = useRef(new TextureLoader());
  const textureRef = useRef<Texture | null>(null);
  const isMountedRef = useRef(true);

  // Load texture when imageUrl changes
  useEffect(() => {
    isMountedRef.current = true;
    console.log('[SeismicSlice] Loading ' + sliceType + ' texture, target dims=' + dimensions[0] + 'x' + dimensions[1]);
    
    // Dispose current texture
    if (textureRef.current) {
      textureRef.current.dispose();
      textureRef.current = null;
    }
    
    let cancelled = false;
    
    loaderRef.current.load(
      imageUrl,
      (loadedTexture) => {
        if (cancelled || !isMountedRef.current) {
          loadedTexture.dispose();
          return;
        }
        
        console.log('[SeismicSlice] ' + sliceType + ' texture loaded: image=' + loadedTexture.image.width + 'x' + loadedTexture.image.height + ', plane=' + dimensions[0] + 'x' + dimensions[1]);
        
        // Configure texture for better quality
        loadedTexture.generateMipmaps = true;
        loadedTexture.minFilter = THREE.LinearMipmapLinearFilter;
        loadedTexture.magFilter = THREE.LinearFilter;
        loadedTexture.anisotropy = 16;
        
        textureRef.current = loadedTexture;
        setTexture(loadedTexture);
      },
      undefined,
      (error) => {
        if (!cancelled && isMountedRef.current) {
          console.error('[SeismicSlice] Texture load error:', error);
        }
      }
    );

    return () => {
      cancelled = true;
      isMountedRef.current = false;
      if (textureRef.current) {
        textureRef.current.dispose();
        textureRef.current = null;
      }
    };
  }, [imageUrl, sliceType, dimensions]);

  if (!texture) {
    return null;
  }

  // Use dimensions DIRECTLY from props - SeismicCanvas ensures uniform 100x100
  // Key on planeGeometry forces recreation if dimensions change
  return (
    <mesh position={position} rotation={rotation}>
      <planeGeometry 
        key={'plane-' + dimensions[0] + '-' + dimensions[1]}
        args={[dimensions[0], dimensions[1]]} 
      />
      <meshBasicMaterial 
        map={texture} 
        side={DoubleSide} 
        transparent={true}
        opacity={opacity}
      />
    </mesh>
  );
};

export const SeismicSlice = memo(SeismicSliceComponent, arePropsEqual);
